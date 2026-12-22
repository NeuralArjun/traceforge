import { Component, lazy, Suspense, type ReactNode } from "react";
import { Route, Routes } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { Empty } from "@/components/shared";
import { Button, Spinner } from "@/components/ui";
import { useGet } from "@/hooks";
import Auth from "@/pages/Auth";
import { ApiError } from "@/services/api";
import type { User } from "@/types";

const Overview = lazy(() => import("@/pages/Overview"));
const Discovery = lazy(() => import("@/pages/Discovery"));
const BrowserStudio = lazy(() => import("@/pages/BrowserStudio"));
const Inspector = lazy(() => import("@/pages/Inspector"));
const Explorer = lazy(() => import("@/pages/Explorer"));
const AIEngineer = lazy(() => import("@/pages/AIEngineer"));
const SdkGenerator = lazy(() => import("@/pages/SdkGenerator"));
const Documentation = lazy(() => import("@/pages/Documentation"));
const Playground = lazy(() => import("@/pages/Playground"));
const Security = lazy(() => import("@/pages/Security"));
const Changes = lazy(() => import("@/pages/Changes"));
const Automation = lazy(() => import("@/pages/Automation"));
const Projects = lazy(() => import("@/pages/Projects"));
const Settings = lazy(() => import("@/pages/Settings"));

class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Empty title="This page failed to load">
        <p>{this.state.error.message}</p>
        <Button onClick={() => window.location.reload()}>Reload</Button>
      </Empty>
    );
  }
}

const page = (element: ReactNode) => (
  <Boundary>
    <Suspense fallback={<Spinner />}>{element}</Suspense>
  </Boundary>
);

export function App() {
  const me = useGet<User>("/auth/me");
  if (me.isLoading) return <Spinner />;
  if (me.error) {
    if (me.error instanceof ApiError && me.error.status === 401) return <Auth />;
    return (
      <Empty title="TraceForge is not reachable">
        <p>{me.error.message}</p>
        <Button onClick={() => void me.refetch()}>Try again</Button>
      </Empty>
    );
  }
  return (
    <Routes>
      <Route element={<Layout user={me.data!} />}>
        <Route index element={page(<Overview />)} />
        <Route path="discovery" element={page(<Discovery />)} />
        <Route path="browser" element={page(<BrowserStudio />)} />
        <Route path="inspector" element={page(<Inspector />)} />
        <Route path="explorer" element={page(<Explorer />)} />
        <Route path="ai" element={page(<AIEngineer />)} />
        <Route path="sdk" element={page(<SdkGenerator />)} />
        <Route path="docs" element={page(<Documentation />)} />
        <Route path="playground" element={page(<Playground />)} />
        <Route path="security" element={page(<Security />)} />
        <Route path="changes" element={page(<Changes />)} />
        <Route path="automation" element={page(<Automation />)} />
        <Route path="projects" element={page(<Projects />)} />
        <Route path="settings" element={page(<Settings />)} />
        <Route path="*" element={<Empty title="Page not found" />} />
      </Route>
    </Routes>
  );
}
