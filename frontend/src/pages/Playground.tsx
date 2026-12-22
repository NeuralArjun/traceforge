import { Plus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { formatBytes, formatTime, JsonView, MethodBadge, PageHeader, RequireProject, StatusBadge } from "@/components/shared";
import { Badge, Button, Card, Field, Input, Modal, Select, Tabs, Textarea } from "@/components/ui";
import { useAction, useProjectGet } from "@/hooks";
import { del, post, put } from "@/services/api";
import { useApp } from "@/stores/app";
import type { RequestDefinition, SendResult } from "@/types";

const BLANK: RequestDefinition = { method: "GET", url: "", query: [], headers: [], body: null, auth: {}, assertions: [] };
const DESTRUCTIVE = ["PUT", "PATCH", "DELETE"];

function Pairs({ label, rows, onChange }: { label: string; rows: [string, string][]; onChange: (rows: [string, string][]) => void }) {
  const set = (index: number, side: 0 | 1, value: string) =>
    onChange(rows.map((row, i) => (i === index ? (side === 0 ? [value, row[1]] : [row[0], value]) : row)));
  return (
    <div className="space-y-1">
      {rows.map(([key, value], i) => (
        <div key={i} className="flex gap-1">
          <Input aria-label={`${label} name`} placeholder="name" value={key} onChange={(e) => set(i, 0, e.target.value)} />
          <Input aria-label={`${label} value`} placeholder="value or {{variable}}" value={value} onChange={(e) => set(i, 1, e.target.value)} />
          <Button size="icon" variant="ghost" aria-label={`Remove ${label}`} onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
        </div>
      ))}
      <Button size="sm" onClick={() => onChange([...rows, ["", ""]])}><Plus className="h-3.5 w-3.5" />Add {label}</Button>
    </div>
  );
}

function Variables() {
  const { projectId } = useApp();
  const variables = useProjectGet<{ id: number; name: string; value: string; secret: boolean }[]>("/variables");
  const [name, setName] = useState("");
  const [value, setValue] = useState("");
  const [secret, setSecret] = useState(true);
  const save = useAction(() => put(`/projects/${projectId}/variables`, { name, value, secret }), () => { setName(""); setValue(""); });
  const remove = useAction((id: number) => del(`/variables/${id}`));
  return (
    <Card title="Environment variables">
      <ul className="mb-2 space-y-1 text-xs">
        {variables.data?.map((v) => (
          <li key={v.id} className="flex items-center gap-2"><code className="text-accent">{`{{${v.name}}}`}</code><span className="min-w-0 flex-1 truncate text-muted">{v.value}</span>
            <Button size="icon" variant="ghost" className="h-6 w-6" aria-label={`Delete variable ${v.name}`} onClick={() => remove.mutate(v.id)}><Trash2 className="h-3 w-3" /></Button></li>
        ))}
      </ul>
      <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
        <Input aria-label="Variable name" required placeholder="name, e.g. token" value={name} onChange={(e) => setName(e.target.value)} />
        <Input aria-label="Variable value" type={secret ? "password" : "text"} autoComplete="off" placeholder="value" value={value} onChange={(e) => setValue(e.target.value)} />
        <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={secret} onChange={(e) => setSecret(e.target.checked)} />Secret (encrypted, never shown again)</label>
        <Button type="submit" size="sm" busy={save.isPending}>Save variable</Button>
      </form>
    </Card>
  );
}

function Workbench() {
  const { projectId, notify } = useApp();
  const initial = (useLocation().state as RequestDefinition | null) ?? BLANK;
  const [request, setRequest] = useState<RequestDefinition>(initial);
  const change = (part: Partial<RequestDefinition>) => setRequest((r) => ({ ...r, ...part }));
  const tabs = ["Query", "Headers", "Body", "Auth", "Assertions", "Code"] as const;
  const [tab, setTab] = useState<(typeof tabs)[number]>("Query");
  const [confirm, setConfirm] = useState(false);
  const [name, setName] = useState("");
  const [collection, setCollection] = useState("Default");
  const [code, setCode] = useState("");
  const requestId = useRef("");
  const history = useProjectGet<{ id: number; method: string; url: string; status: number; duration_ms: number; passed: boolean; created_at: string }[]>("/playground/history");
  const saved = useProjectGet<{ id: number; name: string; collection: string; definition: RequestDefinition }[]>("/playground/saved");

  const send = useAction((confirmed: boolean) => {
    requestId.current = crypto.randomUUID();
    return post<SendResult>(`/projects/${projectId}/playground/send`, { request, confirm_destructive: confirmed, request_id: requestId.current });
  });
  const cancel = useAction(() => post(`/playground/cancel/${requestId.current}`));
  const save = useAction(() => post(`/projects/${projectId}/playground/saved`, { name, collection, request }), () => { setName(""); notify("Request saved. Literal credentials were left out."); });
  const removeSaved = useAction((id: number) => del(`/saved/${id}`));
  const exportCode = useAction((language: string) => post<{ code: string }>("/playground/export", { request, language }), (r) => setCode(r.code));
  const submit = () => (DESTRUCTIVE.includes(request.method) ? setConfirm(true) : send.mutate(false));
  const result = send.data;

  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="flex min-w-0 flex-col gap-3">
        <Card>
          <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <Select aria-label="Method" className="w-28" value={request.method} onChange={(e) => change({ method: e.target.value })}>
              {["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"].map((m) => <option key={m}>{m}</option>)}
            </Select>
            <Input aria-label="URL" required className="min-w-48 flex-1 font-mono text-xs" placeholder="https://api.example.com/items" value={request.url} onChange={(e) => change({ url: e.target.value })} />
            <Button type="submit" variant="primary" busy={send.isPending}>Send</Button>
            {send.isPending && <Button variant="danger" onClick={() => cancel.mutate(undefined)}>Cancel</Button>}
          </form>
          <div className="mt-3"><Tabs tabs={tabs} value={tab} onChange={setTab} /></div>
          {tab === "Query" && <Pairs label="parameter" rows={request.query} onChange={(query) => change({ query })} />}
          {tab === "Headers" && <Pairs label="header" rows={request.headers} onChange={(headers) => change({ headers })} />}
          {tab === "Body" && <Textarea aria-label="JSON body" rows={8} placeholder='{"name": "value"}' value={request.body ?? ""} onChange={(e) => change({ body: e.target.value || null })} />}
          {tab === "Auth" && (
            <div className="grid gap-2 sm:grid-cols-3">
              <Field label="Type"><Select value={request.auth.type ?? ""} onChange={(e) => change({ auth: e.target.value ? { type: e.target.value } : {} })}><option value="">None</option><option value="bearer">Bearer token</option><option value="apikey">API key header</option></Select></Field>
              {request.auth.type === "apikey" && <Field label="Header name"><Input value={request.auth.name ?? ""} onChange={(e) => change({ auth: { ...request.auth, name: e.target.value } })} placeholder="X-API-Key" /></Field>}
              {request.auth.type && <Field label="Token" hint="Prefer {{variable}}"><Input autoComplete="off" value={request.auth.token ?? ""} onChange={(e) => change({ auth: { ...request.auth, token: e.target.value } })} /></Field>}
            </div>
          )}
          {tab === "Assertions" && (
            <div className="space-y-1">
              {request.assertions.map((a, i) => {
                const set = (part: Partial<typeof a>) => change({ assertions: request.assertions.map((x, j) => (j === i ? { ...x, ...part } : x)) });
                return (
                  <div key={i} className="flex flex-wrap gap-1">
                    <Select aria-label="Assertion type" className="w-40" value={a.type} onChange={(e) => set({ type: e.target.value })}>
                      {["status", "max_ms", "header", "json_exists", "json_equals", "schema"].map((t) => <option key={t}>{t}</option>)}
                    </Select>
                    {["header", "json_exists", "json_equals"].includes(a.type) && <Input aria-label="Target" className="w-40" placeholder={a.type === "header" ? "content-type" : "$.items[0].id"} value={a.target ?? ""} onChange={(e) => set({ target: e.target.value })} />}
                    {a.type !== "json_exists" && <Input aria-label="Expected" className="min-w-40 flex-1 font-mono text-xs" placeholder={a.type === "schema" ? '{"type":"object"}' : "expected"} value={a.expected ?? ""} onChange={(e) => set({ expected: e.target.value })} />}
                    <Button size="icon" variant="ghost" aria-label="Remove assertion" onClick={() => change({ assertions: request.assertions.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" /></Button>
                  </div>
                );
              })}
              <Button size="sm" onClick={() => change({ assertions: [...request.assertions, { type: "status", expected: "200" }] })}><Plus className="h-3.5 w-3.5" />Add assertion</Button>
            </div>
          )}
          {tab === "Code" && (
            <div>
              <div className="mb-2 flex flex-wrap gap-1">{["curl", "python", "javascript", "typescript"].map((l) => <Button key={l} size="sm" disabled={!request.url} onClick={() => exportCode.mutate(l)}>{l}</Button>)}</div>
              {code && <><pre className="max-h-64 overflow-auto rounded-md border bg-bg p-3 font-mono text-xs">{code}</pre><Button size="sm" className="mt-1" onClick={() => void navigator.clipboard.writeText(code).then(() => notify("Copied"))}>Copy</Button></>}
            </div>
          )}
        </Card>
        {result && (
          <Card title={<span className="inline-flex flex-wrap items-center gap-2">Response <StatusBadge status={result.status} /><span className="text-xs text-muted">{result.duration_ms} ms · {formatBytes(result.size)}{result.truncated ? " · truncated" : ""}</span></span>}>
            {result.assertions.map((a, i) => <p key={i} className="text-xs"><Badge tone={a.passed ? "ok" : "bad"}>{a.passed ? "pass" : "fail"}</Badge> {a.type} {a.target} — {a.message}</p>)}
            <details className="my-2"><summary className="text-xs font-semibold">Headers</summary><JsonView value={result.headers} /></details>
            <JsonView value={result.body} />
          </Card>
        )}
      </div>
      <div className="flex min-w-0 flex-col gap-3">
        <Card title="Collections">
          <ul className="max-h-48 space-y-1 overflow-auto">
            {saved.data?.map((s) => (
              <li key={s.id} className="flex items-center gap-1">
                <button type="button" className="min-w-0 flex-1 truncate text-left text-xs hover:text-accent" onClick={() => setRequest({ ...BLANK, ...s.definition })}><span className="text-muted">{s.collection} /</span> {s.name}</button>
                <Button size="icon" variant="ghost" className="h-6 w-6" aria-label={`Delete saved request ${s.name}`} onClick={() => removeSaved.mutate(s.id)}><Trash2 className="h-3 w-3" /></Button>
              </li>
            ))}
            {!saved.data?.length && <li className="text-xs text-muted">Nothing saved yet.</li>}
          </ul>
          <form className="mt-2 flex flex-col gap-2 border-t pt-2" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
            <Input aria-label="Request name" required placeholder="Request name" value={name} onChange={(e) => setName(e.target.value)} />
            <Input aria-label="Collection" required value={collection} onChange={(e) => setCollection(e.target.value)} />
            <Button type="submit" size="sm" disabled={!request.url} busy={save.isPending}>Save request</Button>
          </form>
        </Card>
        <Variables />
        <Card title="History">
          <ul className="max-h-60 space-y-1 overflow-auto text-xs">
            {history.data?.map((h) => (
              <li key={h.id} title={formatTime(h.created_at)}>
                <button type="button" className="flex w-full items-center gap-1 text-left" onClick={() => setRequest({ ...BLANK, method: h.method, url: h.url })}>
                  <MethodBadge method={h.method} /><StatusBadge status={h.status} /><span className="truncate font-mono">{h.url}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <Modal open={confirm} onClose={() => setConfirm(false)} title={`Send a ${request.method} request?`}>
        <p><MethodBadge method={request.method} /> <code className="break-all">{request.url}</code></p>
        <p className="mt-2">This can change or delete data on the server.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setConfirm(false)}>Cancel</Button>
          <Button variant="danger" onClick={() => { setConfirm(false); send.mutate(true); }}>Approve and send</Button>
        </div>
      </Modal>
    </div>
  );
}

export default function Playground() {
  return (
    <>
      <PageHeader title="API Playground" subtitle="Test requests against authorized domains, with assertions and code export." />
      <RequireProject><Workbench /></RequireProject>
    </>
  );
}
