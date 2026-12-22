import { ArrowLeft, ArrowRight, Bot, Camera, Download, RotateCw, Square } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Empty, formatTime, MethodBadge, PageHeader, RequireProject, StatusBadge } from "@/components/shared";
import { Badge, Button, Card, Input, Select, Textarea } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, download, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Settings } from "@/types";

const WIDTH = 1280;
const HEIGHT = 800;
interface SessionRow { id: number; status: string; start_url: string; capture_id: number | null; created_at: string }
interface Seen { id: number; method: string; url: string; status: number }
interface Step { action: string; index?: number; text?: string; url?: string; reason?: string }

function useLiveSession(sessionId: number | null) {
  const [frame, setFrame] = useState("");
  const [url, setUrl] = useState("");
  const [requests, setRequests] = useState<Seen[]>([]);
  const [diagnostics, setDiagnostics] = useState<{ level: string; text: string }[]>([]);
  const [connected, setConnected] = useState(false);
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    setFrame("");
    setRequests([]);
    setDiagnostics([]);
    if (!sessionId) return;
    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${window.location.host}/ws/browser/${sessionId}`);
    socket.current = ws;
    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.type === "frame") setFrame(message.data);
      else if (message.type === "url") setUrl(message.url);
      else if (message.type === "request") setRequests((all) => [message.request, ...all].slice(0, 200));
      else if (message.type === "diagnostic") setDiagnostics((all) => [message, ...all].slice(0, 100));
    };
    return () => ws.close();
  }, [sessionId]);

  const send = (input: Record<string, unknown>) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(input));
  };
  return { frame, url, requests, diagnostics, connected, send };
}

function Assistant({ sessionId, initialObjective }: { sessionId: number; initialObjective: string }) {
  const settings = useGet<Settings>("/settings");
  const [objective, setObjective] = useState(initialObjective);
  const [provider, setProvider] = useState("");
  const chosen = provider || (settings.data?.ai_provider !== "builtin" ? settings.data?.ai_provider : "") || "claude";
  const propose = useAction(() => post<{ step: Step; element: { tag?: string; text?: string } | null }>(`/browser/${sessionId}/propose`, { objective, provider: chosen }));
  const execute = useAction((step: Step) => post(`/browser/${sessionId}/execute`, step), () => propose.reset());
  const step = propose.data?.step;

  return (
    <Card title={<span className="inline-flex items-center gap-2"><Bot className="h-4 w-4 text-accent" />AI-assisted navigation</span>}>
      <p className="mb-2 text-xs text-muted">The model proposes one step at a time. Nothing happens until you approve it.</p>
      <Textarea rows={2} aria-label="Objective" value={objective} onChange={(e) => setObjective(e.target.value)} />
      <div className="mt-2 flex gap-2">
        <Select aria-label="AI provider" value={chosen} onChange={(e) => setProvider(e.target.value)}>
          {settings.data?.providers.map((p) => <option key={p.name} value={p.name}>{p.label}</option>)}
        </Select>
        <Button busy={propose.isPending} disabled={objective.length < 3} onClick={() => propose.mutate(undefined)}>Suggest step</Button>
      </div>
      {step && (
        <div className="mt-3 rounded-md border border-accent/50 bg-bg p-3 text-sm">
          <p><Badge tone="warn">{step.action}</Badge> {step.url ?? propose.data?.element?.text ?? (step.index !== undefined ? `element ${step.index}` : "")}{step.text ? ` → “${step.text}”` : ""}</p>
          {step.reason && <p className="mt-1 text-xs text-muted">{step.reason}</p>}
          <div className="mt-2 flex gap-2">
            {step.action !== "done" && <Button size="sm" variant="primary" busy={execute.isPending} onClick={() => execute.mutate(step)}>Approve and run</Button>}
            <Button size="sm" onClick={() => propose.reset()}>Dismiss</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

function Studio() {
  const { projectId, fail } = useApp();
  const [params, setParams] = useSearchParams();
  const sessions = useProjectGet<SessionRow[]>("/browser", 5000);
  const active = sessions.data?.filter((s) => s.status === "active") ?? [];
  const wanted = Number(params.get("session")) || active[0]?.id || null;
  const current = sessions.data?.find((s) => s.id === wanted);
  const sessionId = current?.status === "active" ? current.id : null;
  const live = useLiveSession(sessionId);
  const [address, setAddress] = useState("");
  const [typed, setTyped] = useState("");
  const stop = useAction((id: number) => del(`/browser/${id}`));
  // Stop polling as soon as a session is being ended: a closed session answers 409.
  const detail = useGet<{ history: { url: string }[] }>(sessionId && stop.variables !== sessionId ? `/browser/${sessionId}` : null, 3000);

  useEffect(() => setAddress(live.url), [live.url]);

  const click = (event: MouseEvent<HTMLImageElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    live.send({ type: "click", x: ((event.clientX - box.left) / box.width) * WIDTH, y: ((event.clientY - box.top) / box.height) * HEIGHT });
  };
  const key = (event: KeyboardEvent) => {
    if (event.key === "Tab" || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    if (event.key.length === 1) live.send({ type: "text", text: event.key });
    else live.send({ type: "key", key: event.key });
  };
  const screenshot = () => {
    try {
      download(`/browser/${sessionId}/screenshot`);
    } catch (error) {
      fail(error);
    }
  };

  if (!sessionId) {
    return (
      <Card title="Browser sessions">
        {sessions.data?.length ? (
          <ul className="divide-y">
            {sessions.data.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 py-2">
                <span className="min-w-0 flex-1 truncate font-mono text-xs">{s.start_url}</span>
                <Badge tone={s.status === "active" ? "ok" : "neutral"}>{s.status}</Badge>
                <span className="text-xs text-muted">{formatTime(s.created_at)}</span>
                {s.status === "active" && <Button size="sm" onClick={() => setParams({ session: String(s.id) })}>Open</Button>}
                {s.capture_id && <Button asChild size="sm" variant="ghost"><Link to={`/inspector?capture=${s.capture_id}`}>Traffic</Link></Button>}
              </li>
            ))}
          </ul>
        ) : <Empty title="No browser sessions" />}
        <Button asChild variant="primary" className="mt-3"><Link to="/discovery">Start a new session</Link></Button>
      </Card>
    );
  }

  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="min-w-0">
        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-lg border border-bad/50 bg-bad/10 px-3 py-1.5">
          <span className="h-2 w-2 animate-pulse rounded-full bg-bad" aria-hidden />
          <strong className="text-sm">Capturing traffic</strong>
          <span className="text-xs text-muted">{live.connected ? "live view connected" : "connecting…"}</span>
          <div className="ml-auto flex gap-1">
            <Button size="sm" onClick={screenshot}><Camera className="h-3.5 w-3.5" />Screenshot</Button>
            <Button size="sm" onClick={() => download(`/projects/${projectId}/har?capture_id=${current!.capture_id}`)}><Download className="h-3.5 w-3.5" />HAR</Button>
            <Button size="sm" variant="danger" busy={stop.isPending} onClick={() => stop.mutate(sessionId)}><Square className="h-3.5 w-3.5" />End session</Button>
          </div>
        </div>
        <form className="mb-2 flex gap-1" onSubmit={(e) => { e.preventDefault(); live.send({ type: "navigate", url: address }); }}>
          <Button size="icon" aria-label="Back" onClick={() => live.send({ type: "back" })}><ArrowLeft className="h-4 w-4" /></Button>
          <Button size="icon" aria-label="Forward" onClick={() => live.send({ type: "forward" })}><ArrowRight className="h-4 w-4" /></Button>
          <Button size="icon" aria-label="Reload" onClick={() => live.send({ type: "reload" })}><RotateCw className="h-4 w-4" /></Button>
          <Input aria-label="Address" className="h-8 font-mono text-xs" value={address} onChange={(e) => setAddress(e.target.value)} />
          <Button type="submit" size="sm" className="h-8">Go</Button>
        </form>
        <div tabIndex={0} onKeyDown={key} aria-label="Browser view. Click to interact; keys typed here are sent to the page."
          onWheel={(e) => live.send({ type: "scroll", dx: e.deltaX, dy: e.deltaY })}
          className="aspect-[16/10] overflow-hidden overscroll-contain rounded-lg border bg-white">
          {live.frame
            ? <img alt="Live view of the captured page" className="h-full w-full cursor-pointer" src={`data:image/jpeg;base64,${live.frame}`} onClick={click} draggable={false} />
            : <div className="flex h-full items-center justify-center text-black/60">Waiting for the first frame…</div>}
        </div>
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); live.send({ type: "text", text: typed }); setTyped(""); }}>
          <Input aria-label="Text to type into the page" placeholder="Type into the focused field of the page" value={typed} onChange={(e) => setTyped(e.target.value)} />
          <Button type="submit">Type</Button>
          <Button onClick={() => live.send({ type: "key", key: "Enter" })}>Enter</Button>
        </form>
      </div>
      <div className="flex min-w-0 flex-col gap-3">
        <Assistant sessionId={sessionId} initialObjective={params.get("objective") ?? ""} />
        <Card title={`Requests (${live.requests.length})`}>
          <ul className="max-h-64 space-y-1 overflow-auto text-xs">
            {live.requests.map((r) => (
              <li key={r.id} className="flex items-center gap-2"><MethodBadge method={r.method} /><StatusBadge status={r.status} /><span className="truncate font-mono" title={r.url}>{r.url}</span></li>
            ))}
            {!live.requests.length && <li className="text-muted">Interact with the page to capture requests.</li>}
          </ul>
        </Card>
        <Card title="History">
          <ol className="max-h-32 space-y-1 overflow-auto font-mono text-[11px]">
            {detail.data?.history.map((h, i) => <li key={i} className="truncate" title={h.url}>{h.url}</li>)}
            {!detail.data?.history.length && <li className="text-muted">No pages visited yet.</li>}
          </ol>
        </Card>
        <Card title="Diagnostics">
          <ul className="max-h-40 space-y-1 overflow-auto font-mono text-[11px]">
            {live.diagnostics.map((d, i) => <li key={i} className={d.level === "error" ? "text-bad" : d.level === "warning" ? "text-warn" : "text-muted"}>{d.text}</li>)}
            {!live.diagnostics.length && <li className="text-muted">No messages.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}

export default function BrowserStudio() {
  return (
    <>
      <PageHeader title="Browser Studio" subtitle="An isolated, always-visible browser. Only authorized domains are recorded." />
      <RequireProject><Studio /></RequireProject>
    </>
  );
}
