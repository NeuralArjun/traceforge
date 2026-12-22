import { useState } from "react";
import { Link } from "react-router-dom";
import { Empty, PageHeader, RequireProject, RichText } from "@/components/shared";
import { Badge, Button, Card, cn, Input, Select, Tabs, Textarea } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Settings } from "@/types";

interface Message { id: number; role: string; content: string; citations: { type: string; id: number; label: string }[] }
interface ChatSession { id: number; title: string }
interface Analysis {
  services: string[]; authentication: string[]; paginated: string[]; inconsistencies: string[];
  related: Record<string, string[]>; repeated_parameters: Record<string, string[]>;
}

const SUGGESTIONS = [
  "Which endpoints require authentication?", "Explain the API to a beginner.", "Why would a request get a 403?",
  "Find duplicate requests.", "Generate a Python client for this API.", "Write tests for the main endpoint.",
];

function Chat() {
  const { projectId } = useApp();
  const settings = useGet<Settings>("/settings");
  const sessions = useProjectGet<ChatSession[]>("/ai/sessions");
  const [sessionId, setSessionId] = useState<number | null>(null);
  const history = useGet<Message[]>(sessionId ? `/ai/sessions/${sessionId}` : null);
  const [provider, setProvider] = useState("");
  const [model, setModel] = useState("");
  const [message, setMessage] = useState("");
  const chosen = provider || settings.data?.ai_provider || "builtin";
  const models = useGet<{ models: string[]; default: string }>(chosen !== "builtin" ? `/ai/providers/${chosen}/models` : null);
  const send = useAction(
    (text: string) => post<{ session_id: number; message: Message }>(`/projects/${projectId}/ai/chat`, { message: text, session_id: sessionId, provider: chosen, model: model || (provider ? "" : settings.data?.ai_model ?? "") }),
    (reply) => { setSessionId(reply.session_id); setMessage(""); },
  );
  const remove = useAction((id: number) => del(`/ai/sessions/${id}`), () => setSessionId(null));
  const messages = sessionId ? history.data ?? [] : [];

  return (
    <div className="grid gap-3 lg:grid-cols-[16rem_minmax(0,1fr)]">
      <Card title="Conversations" actions={<Button size="sm" onClick={() => setSessionId(null)}>New</Button>}>
        <ul className="max-h-[60vh] space-y-1 overflow-auto">
          {sessions.data?.map((s) => (
            <li key={s.id} className="flex items-center gap-1">
              <button type="button" className={cn("min-w-0 flex-1 truncate rounded px-2 py-1 text-left hover:bg-raised", s.id === sessionId && "bg-raised")} onClick={() => setSessionId(s.id)}>{s.title}</button>
              <Button size="sm" variant="ghost" aria-label={`Delete conversation ${s.title}`} onClick={() => remove.mutate(s.id)}>×</Button>
            </li>
          ))}
          {!sessions.data?.length && <li className="text-muted">None yet.</li>}
        </ul>
      </Card>
      <Card title="Ask about this project's captures">
        <div className="mb-3 flex flex-wrap gap-2">
          <Select aria-label="Provider" className="w-auto" value={chosen} onChange={(e) => { setProvider(e.target.value); setModel(""); }}>
            <option value="builtin">Built-in analysis (no model)</option>
            {settings.data?.providers.map((p) => <option key={p.name} value={p.name}>{p.label}</option>)}
          </Select>
          {chosen !== "builtin" && (
            <>
              <Input aria-label="Model" className="w-56" list="models" placeholder={models.data?.default ?? "default model"} value={model} onChange={(e) => setModel(e.target.value)} />
              <datalist id="models">{models.data?.models.map((m) => <option key={m} value={m} />)}</datalist>
            </>
          )}
          {models.error && <span className="text-xs text-warn">{models.error.message}</span>}
        </div>
        <div className="max-h-[52vh] space-y-3 overflow-auto">
          {!messages.length && (
            <div className="flex flex-wrap gap-2">
              {SUGGESTIONS.map((s) => <Button key={s} size="sm" onClick={() => send.mutate(s)}>{s}</Button>)}
            </div>
          )}
          {messages.map((m) => (
            <article key={m.id} className={cn("rounded-lg border p-3", m.role === "user" ? "ml-8 bg-raised" : "mr-4 bg-bg")}>
              <RichText text={m.content} />
              {m.citations.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {m.citations.map((c) => (
                    <Link key={`${c.type}${c.id}`} to={c.type === "endpoint" ? `/explorer?endpoint=${c.id}` : `/inspector?request=${c.id}`}>
                      <Badge tone="info">{c.type === "endpoint" ? "E" : "R"}{c.id} · {c.label}</Badge>
                    </Link>
                  ))}
                </div>
              )}
            </article>
          ))}
          {send.isPending && <p className="text-muted">Working…</p>}
        </div>
        <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (message.trim()) send.mutate(message); }}>
          <Textarea aria-label="Your question" rows={2} className="font-sans text-sm" value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Ask about endpoints, errors, schemas or client code" />
          <Button type="submit" variant="primary" busy={send.isPending}>Send</Button>
        </form>
        <p className="mt-1 text-xs text-muted">Captured data is redacted before it reaches any model. Keys stay on the server.</p>
      </Card>
    </div>
  );
}

function AnalysisView() {
  const { data } = useProjectGet<Analysis>("/ai/analysis");
  if (!data?.services.length) return <Empty title="Nothing to analyze yet" />;
  const group = (title: string, entries: Record<string, string[]>) => (
    <Card title={title}>
      <ul className="space-y-1 text-xs">
        {Object.entries(entries).map(([k, v]) => <li key={k}><code>{k}</code> <span className="text-muted">{v.join(", ")}</span></li>)}
        {!Object.keys(entries).length && <li className="text-muted">None found.</li>}
      </ul>
    </Card>
  );
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <Card title="Services and authentication">
        <p>{data.services.join(", ")}</p>
        <p className="mt-2">{data.authentication.length ? data.authentication.map((a) => <Badge key={a} tone="warn" className="mr-1">{a}</Badge>) : "No authentication observed."}</p>
        <p className="mt-2 text-xs text-muted">Paginated: {data.paginated.join(", ") || "none"}</p>
      </Card>
      <Card title="Inconsistencies">
        <ul className="list-disc space-y-1 pl-5">{data.inconsistencies.map((i) => <li key={i}>{i}</li>)}</ul>
        {!data.inconsistencies.length && <p className="text-muted">None detected.</p>}
      </Card>
      {group("Related endpoints", data.related)}
      {group("Repeated parameters", data.repeated_parameters)}
    </div>
  );
}

function Usage() {
  const { data } = useProjectGet<{ provider: string; model: string; calls: number; input_tokens: number; output_tokens: number }[]>("/ai/usage");
  if (!data?.length) return <Empty title="No model calls yet" />;
  return (
    <Card title="Token usage">
      <table className="w-full text-left">
        <thead className="text-xs text-muted"><tr><th>Provider</th><th>Model</th><th>Calls</th><th>Input tokens</th><th>Output tokens</th></tr></thead>
        <tbody>{data.map((u) => <tr key={u.provider + u.model} className="border-t"><td className="py-1">{u.provider}</td><td>{u.model}</td><td>{u.calls}</td><td>{u.input_tokens}</td><td>{u.output_tokens}</td></tr>)}</tbody>
      </table>
    </Card>
  );
}

export default function AIEngineer() {
  const tabs = ["Assistant", "Analysis", "Usage"] as const;
  const [tab, setTab] = useState<(typeof tabs)[number]>("Assistant");
  return (
    <>
      <PageHeader title="AI API Engineer" subtitle="Explains, analyzes and writes code from your authorized captures, citing its evidence." />
      <RequireProject>
        <Tabs tabs={tabs} value={tab} onChange={setTab} />
        {tab === "Assistant" ? <Chat /> : tab === "Analysis" ? <AnalysisView /> : <Usage />}
      </RequireProject>
    </>
  );
}
