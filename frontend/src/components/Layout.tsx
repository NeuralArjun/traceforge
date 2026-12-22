import {
  Activity, BookOpen, Bot, Boxes, FolderKanban, GitCompare, LayoutDashboard, LogOut, Menu, Moon, MonitorPlay,
  Radar, Route, Send, Settings, ShieldCheck, Sun, Workflow, X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Logo } from "@/components/Logo";
import { Button, cn, Select } from "@/components/ui";
import { useAction, useGet } from "@/hooks";
import { post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Project, User } from "@/types";

export const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/discovery", label: "API Discovery", icon: Radar },
  { to: "/browser", label: "Browser Studio", icon: MonitorPlay },
  { to: "/inspector", label: "Network Inspector", icon: Activity },
  { to: "/explorer", label: "API Explorer", icon: Route },
  { to: "/ai", label: "AI Engineer", icon: Bot },
  { to: "/sdk", label: "SDK Generator", icon: Boxes },
  { to: "/docs", label: "Documentation", icon: BookOpen },
  { to: "/playground", label: "API Playground", icon: Send },
  { to: "/security", label: "Security Center", icon: ShieldCheck },
  { to: "/changes", label: "Change Intelligence", icon: GitCompare },
  { to: "/automation", label: "Automation Studio", icon: Workflow },
  { to: "/projects", label: "Projects", icon: FolderKanban },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

export function Layout({ user }: { user: User }) {
  const { projectId, setProjectId, theme, toggleTheme } = useApp();
  const projects = useGet<Project[]>("/projects");
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const logout = useAction(() => post("/auth/logout"), () => window.location.assign("/"));

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!projects.data) return;
    if (!projects.data.some((p) => p.id === projectId)) setProjectId(projects.data[0]?.id ?? null);
  }, [projects.data, projectId, setProjectId]);

  return (
    <div className="flex min-h-screen">
      {open && <button type="button" aria-label="Close menu" className="fixed inset-0 z-20 bg-black/50 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={cn("fixed inset-y-0 left-0 z-30 flex w-60 flex-col border-r bg-panel transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0", open ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex items-center justify-between px-4 py-4">
          <Logo />
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X className="h-4 w-4" /></Button>
        </div>
        <div className="px-3 pb-3">
          <Select aria-label="Current project" value={projectId ?? ""} onChange={(e) => setProjectId(Number(e.target.value) || null)}>
            {!projects.data?.length && <option value="">No projects yet</option>}
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </div>
        <nav aria-label="Main" className="flex-1 overflow-y-auto px-2">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => cn("mb-0.5 flex items-center gap-2.5 rounded-md px-2.5 py-1.5", isActive ? "bg-raised font-medium text-text" : "text-muted hover:bg-raised hover:text-text")}>
              {({ isActive }) => (<><Icon className={cn("h-4 w-4", isActive && "text-accent")} aria-hidden />{label}</>)}
            </NavLink>
          ))}
        </nav>
        <div className="flex items-center gap-1 border-t p-2">
          <span className="min-w-0 flex-1 truncate px-2 text-xs text-muted" title={user.email}>{user.email}</span>
          <Button variant="ghost" size="icon" aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`} onClick={toggleTheme}>
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </Button>
          <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => logout.mutate(undefined)}><LogOut className="h-4 w-4" /></Button>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-10 flex items-center gap-3 border-b bg-panel px-3 py-2 lg:hidden">
          <Button variant="ghost" size="icon" aria-label="Open menu" onClick={() => setOpen(true)}><Menu className="h-5 w-5" /></Button>
          <Logo size={24} />
        </div>
        <main key={location.pathname} className="page-enter mx-auto max-w-[1500px] p-4 md:p-6"><Outlet /></main>
      </div>
    </div>
  );
}
