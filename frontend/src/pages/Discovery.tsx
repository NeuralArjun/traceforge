import { Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, formatTime, PageHeader, RequireProject } from "@/components/shared";
import { Badge, Button, Card, Field, Input, Textarea } from "@/components/ui";
import { useAction, useProjectGet } from "@/hooks";
import { del, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Capture, Domain } from "@/types";

export function DomainManager() {
  const { projectId } = useApp();
  const domains = useProjectGet<Domain[]>("/domains");
  const [hostname, setHostname] = useState("");
  const [port, setPort] = useState("");
  const [attested, setAttested] = useState(false);
  const add = useAction(
    () => post(`/projects/${projectId}/domains`, { hostname, port: Number(port) || 0, attested }),
    () => { setHostname(""); setPort(""); setAttested(false); },
  );
  const remove = useAction((id: number) => del(`/projects/${projectId}/domains/${id}`));

  return (
    <Card title="Authorized domains">
      <p className="mb-2 text-xs text-muted">Nothing is requested or captured outside this list. Internal networks and cloud metadata addresses are always blocked.</p>
      <ul className="mb-3 flex flex-wrap gap-2">
        {domains.data?.map((d) => (
          <li key={d.id} className="inline-flex items-center gap-1 rounded-md border bg-raised py-0.5 pl-2 font-mono text-xs">
            {d.hostname}{d.port ? `:${d.port}` : ""}
            <Button variant="ghost" size="icon" className="h-6 w-6" aria-label={`Remove ${d.hostname}`} onClick={() => remove.mutate(d.id)}><Trash2 className="h-3 w-3" /></Button>
          </li>
        ))}
        {domains.data?.length === 0 && <li className="text-muted">None yet.</li>}
      </ul>
      <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined); }}>
        <div className="grid grid-cols-[1fr_6rem] gap-2">
          <Field label="Host name"><Input required value={hostname} onChange={(e) => setHostname(e.target.value)} placeholder="api.example.com" /></Field>
          <Field label="Port"><Input inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value)} placeholder="80/443" /></Field>
        </div>
        <label className="flex items-start gap-2 text-xs">
          <input type="checkbox" checked={attested} onChange={(e) => setAttested(e.target.checked)} />
          I own this site or have permission to analyze it, and I will follow its terms.
        </label>
        <Button type="submit" variant="primary" disabled={!attested} busy={add.isPending}>Authorize domain</Button>
      </form>
    </Card>
  );
}

interface Check { reachable: boolean; status?: number; notes: string[] }

function StartDiscovery() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const [url, setUrl] = useState("");
  const [objective, setObjective] = useState("");
  const [allowWrites, setAllowWrites] = useState(false);
  const body = { url, objective, allow_writes: allowWrites };
  const check = useAction(() => post<Check>(`/projects/${projectId}/browser/check`, body));
  const start = useAction(() => post<{ id: number }>(`/projects/${projectId}/browser`, body), (session) =>
    navigate(`/browser?session=${session.id}&objective=${encodeURIComponent(objective)}`));

  return (
    <Card title="New discovery">
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); start.mutate(undefined); }}>
        <Field label="Start URL (must be on an authorized domain)">
          <Input required type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://127.0.0.1:8765/" />
        </Field>
        <Field label="What do you want to learn?" hint="Used by AI-assisted navigation and shown in the capture.">
          <Textarea rows={3} maxLength={1000} value={objective} onChange={(e) => setObjective(e.target.value)} placeholder="Find the endpoints behind product search and pagination." />
        </Field>
        <label className="flex items-start gap-2 text-xs">
          <input type="checkbox" checked={allowWrites} onChange={(e) => setAllowWrites(e.target.checked)} />
          Allow PUT, PATCH and DELETE requests from the page. Off by default so browsing cannot change data.
        </label>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" busy={start.isPending}>Open browser and capture</Button>
          <Button disabled={!url} busy={check.isPending} onClick={() => check.mutate(undefined)}>Check compatibility</Button>
        </div>
      </form>
      {check.data && (
        <div className="mt-3 rounded-md border bg-bg p-3 text-xs">
          <Badge tone={check.data.reachable ? "ok" : "bad"}>{check.data.reachable ? `Reachable (${check.data.status})` : "Unreachable"}</Badge>
          <ul className="mt-2 list-disc pl-5">{check.data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
          {check.data.reachable && !check.data.notes.length && <p className="mt-1 text-muted">No compatibility issues detected.</p>}
        </div>
      )}
    </Card>
  );
}

function Captures() {
  const { projectId, notify, fail } = useApp();
  const captures = useProjectGet<Capture[]>("/captures");
  const remove = useAction((id: number) => del(`/captures/${id}`), () => notify("Capture deleted"));
  const rebuild = useAction(() => post<{ endpoints: number }>(`/projects/${projectId}/endpoints/rebuild`), (r) => notify(`${r.endpoints} endpoints in the inventory`));
  const importHar = useAction(
    (input: { name: string; har: unknown }) => post<{ requests: number; endpoints: number }>(`/projects/${projectId}/captures/har`, input),
    (r) => notify(`Imported ${r.requests} requests, ${r.endpoints} endpoints`),
  );

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      importHar.mutate({ name: file.name.slice(0, 160), har: JSON.parse(await file.text()) });
    } catch {
      fail(new Error("That file is not valid HAR (JSON)."));
    }
  };

  return (
    <Card title="Captures" className="lg:col-span-2" actions={<>
      <Button size="sm" busy={rebuild.isPending} onClick={() => rebuild.mutate(undefined)}>Rebuild inventory</Button>
      <Button size="sm" asChild>
        <label className="cursor-pointer"><Upload className="h-3.5 w-3.5" />Import HAR
          <input type="file" accept=".har,application/json" className="sr-only" onChange={(e) => { void onFile(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
      </Button>
    </>}>
      {captures.data?.length === 0 && <Empty title="No captures yet" />}
      <ul className="divide-y">
        {captures.data?.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2 py-2">
            <span className="min-w-0 flex-1 truncate">{c.name}</span>
            <Badge>{c.source}</Badge>
            <span className="text-xs text-muted">{c.requests} requests · {formatTime(c.created_at)}</span>
            <Button asChild size="sm" variant="ghost"><Link to={`/inspector?capture=${c.id}`}>Inspect</Link></Button>
            <Button size="icon" variant="ghost" aria-label={`Delete capture ${c.name}`} onClick={() => remove.mutate(c.id)}><Trash2 className="h-4 w-4" /></Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function Discovery() {
  return (
    <>
      <PageHeader title="API Discovery" subtitle="Authorize a domain, browse it, and TraceForge builds the API inventory." />
      <RequireProject>
        <div className="grid gap-3 lg:grid-cols-2">
          <StartDiscovery />
          <DomainManager />
          <Captures />
        </div>
      </RequireProject>
    </>
  );
}
