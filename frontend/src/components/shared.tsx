import { Inbox } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, cn, type Tone } from "@/components/ui";
import { useApp } from "@/stores/app";

const methodTone: Record<string, Tone> = { GET: "info", POST: "ok", PUT: "warn", PATCH: "warn", DELETE: "bad" };
export const MethodBadge = ({ method }: { method: string }) => (
  <Badge tone={methodTone[method] ?? "neutral"} className="w-[52px] justify-center font-mono">{method}</Badge>
);

export function StatusBadge({ status }: { status: number }) {
  const tone: Tone = status === 0 || status >= 500 ? "bad" : status >= 400 ? "warn" : status >= 300 ? "info" : "ok";
  return <Badge tone={tone} className="font-mono">{status || "failed"}</Badge>;
}

export const severityTone: Record<string, Tone> = {
  critical: "bad", high: "bad", medium: "warn", low: "info", info: "neutral",
  Breaking: "bad", "Potentially breaking": "warn", Minor: "info", Informational: "neutral",
};

export function PageHeader({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        <p className="text-muted">{subtitle}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </header>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center text-muted">
      <Inbox className="h-7 w-7" aria-hidden />
      <p className="font-medium text-text">{title}</p>
      {children}
    </div>
  );
}

export function RequireProject({ children }: { children: ReactNode }) {
  const { projectId } = useApp();
  if (projectId) return <>{children}</>;
  return (
    <Empty title="Select a project first">
      <p>Everything here belongs to a project.</p>
      <Button asChild variant="primary"><Link to="/projects">Go to Projects</Link></Button>
    </Empty>
  );
}

const TOKEN = /("(?:\\.|[^"\\])*"(?:\s*:)?|\btrue\b|\bfalse\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g;

/** Pretty-printed, highlighted JSON rendered as React nodes (captured text is never treated as HTML). */
export function JsonView({ value, className }: { value: unknown; className?: string }) {
  let text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (typeof value === "string") {
    try {
      text = JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      /* not JSON: show as is */
    }
  }
  if (!text) return <p className="text-muted">Empty</p>;
  const shown = text.length > 100_000 ? `${text.slice(0, 100_000)}\n… truncated for display` : text;
  return (
    <pre className={cn("max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-md border bg-bg p-3 font-mono text-xs", className)}>
      {shown.split(TOKEN).map((part, index) => {
        if (index % 2 === 0) return <Fragment key={index}>{part}</Fragment>;
        const color = part.endsWith(":") ? "text-info" : part.startsWith('"') ? "text-ok" : "text-warn";
        return <span key={index} className={color}>{part}</span>;
      })}
    </pre>
  );
}

/** Enough Markdown for explanations and chat: paragraphs, fenced code, bold and inline code. */
export function RichText({ text }: { text: string }) {
  const inline = (line: string) =>
    line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
      if (part.startsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
      if (part.startsWith("`")) return <code key={i} className="rounded bg-raised px-1 font-mono text-[12px]">{part.slice(1, -1)}</code>;
      return <Fragment key={i}>{part}</Fragment>;
    });
  return (
    <div className="space-y-2 leading-relaxed">
      {text.split(/```/).map((block, index) =>
        index % 2 ? (
          <pre key={index} className="overflow-auto rounded-md border bg-bg p-3 font-mono text-xs">{block.replace(/^[\w-]*\n/, "")}</pre>
        ) : (
          block.split(/\n{2,}/).filter((p) => p.trim()).map((paragraph, i) => (
            <p key={`${index}-${i}`} className="whitespace-pre-wrap">{inline(paragraph.trim())}</p>
          ))
        ),
      )}
    </div>
  );
}

export const formatBytes = (size: number) => (size < 1024 ? `${size} B` : size < 1_048_576 ? `${(size / 1024).toFixed(1)} KB` : `${(size / 1_048_576).toFixed(1)} MB`);
export const formatTime = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
