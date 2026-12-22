import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import { NAV } from "@/components/Layout";
import { JsonView, RichText } from "@/components/shared";
import { api } from "@/services/api";
import { AppProvider } from "@/stores/app";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function renderApp(routes: Record<string, () => Response>, path = "/") {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, init });
    return (routes[url] ?? (() => json([])))();
  }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><AppProvider><App /></AppProvider></MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("app", () => {
  it("asks signed-out visitors to sign in and posts with the CSRF header", async () => {
    const calls = renderApp({
      "/api/auth/me": () => json({ detail: "Sign in required" }, 401),
      "/api/auth/login": () => json({ detail: "Wrong e-mail or password" }, 401),
    });
    await userEvent.type(await screen.findByLabelText("E-mail"), "a@example.test");
    await userEvent.type(screen.getByLabelText(/password/i), "test-only-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Wrong e-mail or password")).toBeInTheDocument();
    const login = calls.find((c) => c.url === "/api/auth/login")!;
    expect((login.init.headers as Record<string, string>)["x-traceforge"]).toBe("1");
  });

  it("shows every navigation entry and switches theme", async () => {
    renderApp({
      "/api/auth/me": () => json({ id: 1, email: "a@example.test" }),
      "/api/projects": () => json([]),
    }, "/explorer");
    expect(await screen.findByText("Select a project first")).toBeInTheDocument();
    for (const item of NAV) expect(screen.getAllByRole("link", { name: item.label }).length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Switch to light theme" }));
    expect(document.documentElement).toHaveClass("light");
  });
});

describe("rendering untrusted data", () => {
  it("never turns captured text into markup", () => {
    const { container } = render(<><JsonView value={'{"name":"<img src=x onerror=alert(1)>"}'} /><RichText text="<script>alert(1)</script> and **bold**" /></>);
    expect(container.querySelector("img,script")).toBeNull();
    expect(container.querySelector("strong")).toHaveTextContent("bold");
  });

  it("surfaces validation errors from the API", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: [{ loc: ["body", "name"], msg: "Field required" }] }, 422)));
    await expect(api("/projects")).rejects.toThrow("name: Field required");
  });
});
