import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "../documentation/screenshots";
const problems: string[] = [];

const shot = (page: Page, name: string) => page.screenshot({ path: `${SHOTS}/${name}.png` });
const open = async (page: Page, label: string) => {
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: label }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
};

test("discover, understand, test, generate and secure the sample shop", async ({ page }) => {
  page.on("pageerror", (error) => problems.push(`pageerror ${error.message}`));
  page.on("console", (message) => {
    // The first /auth/me answers 401 by design, which Chromium logs.
    if (message.type() === "error" && !message.text().includes("401")) problems.push(`${page.url()} ${message.text()}`);
  });

  await page.goto("/");
  await page.getByRole("button", { name: /Create an account/ }).click();
  await page.getByLabel("E-mail").fill("demo@example.test");
  await page.getByLabel(/^Password/).fill(`test-${randomUUID()}`);
  await page.getByRole("button", { name: "Create account" }).click();

  await open(page, "Projects");
  await page.getByLabel("New project name").fill("Sample Shop");
  await page.getByRole("button", { name: "Create project" }).click();
  await page.getByLabel("Host name").fill("127.0.0.1");
  await page.getByLabel("Port").fill("8765");
  await page.getByLabel(/I own this site/).check();
  await page.getByRole("button", { name: "Authorize domain" }).click();
  await expect(page.getByRole("button", { name: "Remove 127.0.0.1" })).toBeVisible();

  await open(page, "API Discovery");
  await page.getByLabel(/Start URL/).fill("http://127.0.0.1:8765/");
  await page.getByRole("button", { name: "Check compatibility" }).click();
  await expect(page.getByText("Reachable (200)")).toBeVisible();
  await page.getByRole("button", { name: "Open browser and capture" }).click();
  await expect(page.getByAltText("Live view of the captured page")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Reload" }).click();
  await expect(page.getByRole("heading", { name: /Requests \([1-9]/ })).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(1500);
  await shot(page, "browser-studio");
  await page.getByRole("button", { name: "End session" }).click();
  await expect(page.getByRole("link", { name: "Start a new session" })).toBeVisible();

  await open(page, "Network Inspector");
  await page.getByRole("button", { name: /\/api\/me$/ }).first().click();
  await page.getByRole("tab", { name: "Response" }).click();
  await expect(page.getByText("Demo Shopper")).toBeVisible();
  await shot(page, "network-inspector");

  await open(page, "API Explorer");
  await expect(page.getByRole("heading", { name: /endpoints$/ })).toBeVisible();
  await page.getByRole("button", { name: /\/api\/products \d/ }).click();
  await expect(page.getByText("Response 200 schema")).toBeVisible();
  await shot(page, "api-explorer");

  await open(page, "AI Engineer");
  await page.getByRole("button", { name: "Which endpoints require authentication?" }).click();
  await expect(page.locator("article").nth(1)).toContainText("/api/me");
  await shot(page, "ai-engineer");

  await open(page, "SDK Generator");
  await page.getByRole("button", { name: "Generate", exact: true }).click();
  await expect(page.getByRole("button", { name: "ZIP" })).toBeVisible();
  await expect(page.locator(".view-lines")).toContainText("class", { timeout: 20_000 });
  await shot(page, "sdk-generator");

  await open(page, "Documentation");
  await page.getByRole("button", { name: "Generate from inventory" }).click();
  await page.getByRole("tab", { name: "Edit" }).click();
  await expect(page.locator(".view-lines")).toContainText("openapi", { timeout: 20_000 });
  await page.getByRole("button", { name: "Validate" }).click();
  await expect(page.getByText("Valid OpenAPI document.")).toBeVisible();
  await page.getByRole("tab", { name: "Viewer" }).click();
  await shot(page, "documentation");

  await open(page, "API Playground");
  await page.getByLabel("URL").fill("http://127.0.0.1:8765/api/products");
  await page.getByRole("tab", { name: "Assertions" }).click();
  await page.getByRole("button", { name: "Add assertion" }).click();
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("pass", { exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Code" }).click();
  await page.getByRole("button", { name: "python" }).click();
  await expect(page.getByText("import httpx")).toBeVisible();
  await shot(page, "playground");
  await page.getByLabel("Method").selectOption("DELETE");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("dialog")).toContainText("change or delete data");
  await page.getByRole("button", { name: "Cancel" }).click();

  await open(page, "Security Center");
  await page.getByRole("button", { name: "Scan traffic and SDKs" }).click();
  await expect(page.getByRole("heading", { name: /Findings \([1-9]/ })).toBeVisible();
  await shot(page, "security-center");

  await open(page, "API Discovery");
  await page.getByLabel(/Start URL/).fill("http://127.0.0.1:8765/");
  await page.getByRole("button", { name: "Open browser and capture" }).click();
  await expect(page.getByAltText("Live view of the captured page")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "End session" }).click();

  await open(page, "Change Intelligence");
  await page.getByLabel("Before").selectOption({ index: 2 });
  await page.getByLabel("After").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("button", { name: "Approve and regenerate SDKs" })).toBeVisible();
  await shot(page, "change-intelligence");

  await open(page, "Automation Studio");
  for (const node of ["Extract endpoints", "Manual approval", "Generate OpenAPI"]) {
    await page.getByRole("button", { name: `+ ${node}` }).click();
  }
  await page.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Run", exact: true }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click({ timeout: 20_000 });
  await expect(page.getByText("succeeded").first()).toBeVisible({ timeout: 20_000 });
  await shot(page, "automation-studio");

  await open(page, "Settings");
  await expect(page.getByText("Audit log")).toBeVisible();
  await open(page, "Overview");
  await expect(page.getByText("Captured requests, last 14 days")).toBeVisible();
  await page.waitForTimeout(800);
  await shot(page, "overview");
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await shot(page, "overview-light");

  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/", "/inspector", "/playground", "/automation", "/explorer"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(500);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${path} scrolls sideways on a phone`).toBeLessThanOrEqual(1);
  }
  await shot(page, "mobile");

  expect(problems, problems.join("\n")).toEqual([]);
});
