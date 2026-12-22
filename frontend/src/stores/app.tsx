import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

interface Toast { id: number; text: string; tone: "ok" | "bad" }
interface AppState {
  projectId: number | null;
  setProjectId: (id: number | null) => void;
  theme: "dark" | "light";
  toggleTheme: () => void;
  notify: (text: string, tone?: Toast["tone"]) => void;
  fail: (error: unknown) => void;
}

const Context = createContext<AppState | null>(null);

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage can be unavailable in private windows */
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [projectId, setProject] = useState<number | null>(() => Number(stored("tf.project")) || null);
  const [theme, setTheme] = useState<"dark" | "light">(() => (stored("tf.theme") === "light" ? "light" : "dark"));
  const [toasts, setToasts] = useState<Toast[]>([]);

  useEffect(() => {
    document.documentElement.classList.toggle("light", theme === "light");
    remember("tf.theme", theme);
  }, [theme]);

  const notify = useCallback((text: string, tone: Toast["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-3), { id, text, tone }]);
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), tone === "bad" ? 8000 : 3500);
  }, []);
  const fail = useCallback((error: unknown) => notify(error instanceof Error ? error.message : String(error), "bad"), [notify]);
  const setProjectId = useCallback((id: number | null) => {
    setProject(id);
    remember("tf.project", String(id ?? ""));
  }, []);

  const value = useMemo(
    () => ({ projectId, setProjectId, theme, toggleTheme: () => setTheme((t) => (t === "dark" ? "light" : "dark")), notify, fail }),
    [projectId, setProjectId, theme, notify, fail],
  );
  return (
    <Context.Provider value={value}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex max-w-sm flex-col gap-2" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`page-enter rounded-lg border bg-raised px-4 py-3 shadow-lg ${t.tone === "bad" ? "border-bad text-bad" : "border-ok"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </Context.Provider>
  );
}

export function useApp() {
  const state = useContext(Context);
  if (!state) throw new Error("useApp must be used inside AppProvider");
  return state;
}
