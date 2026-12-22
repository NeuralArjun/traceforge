import { Trash2 } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Empty, JsonView, MethodBadge, PageHeader, RequireProject } from "@/components/shared";
import { Badge, Button, Card, Select, Spinner, Tabs } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, download, post, put } from "@/services/api";
import { useApp } from "@/stores/app";

const CodeEditor = lazy(() => import("@/components/CodeEditor"));

interface Operation {
  summary?: string; description?: string; security?: unknown[];
  parameters?: { name: string; in: string; required?: boolean; schema?: { type?: string } }[];
  requestBody?: unknown; responses?: Record<string, { description?: string; content?: unknown }>;
}
interface SpecDetail { id: number; title: string; version: number; yaml: string; markdown: string; content: { paths: Record<string, Record<string, Operation>> } }

function Viewer({ spec }: { spec: SpecDetail }) {
  return (
    <div className="space-y-2">
      {Object.entries(spec.content.paths ?? {}).flatMap(([path, operations]) =>
        Object.entries(operations).filter(([method]) => method !== "parameters").map(([method, op]) => (
          <details key={method + path} className="rounded-lg border bg-bg p-2">
            <summary className="flex flex-wrap items-center gap-2">
              <MethodBadge method={method.toUpperCase()} /><code className="break-all">{path}</code>
              <span className="text-xs text-muted">{op.summary}</span>{op.security?.length ? <Badge tone="warn">auth</Badge> : null}
            </summary>
            <div className="mt-2 space-y-2 pl-2 text-xs">
              {op.description && <p>{op.description}</p>}
              {op.parameters?.map((p) => <p key={p.in + p.name}><code>{p.name}</code> · {p.in} · {p.schema?.type ?? "any"}{p.required ? " · required" : ""}</p>)}
              {op.requestBody != null && (<><h4 className="font-semibold">Request body</h4><JsonView value={op.requestBody} /></>)}
              {Object.entries(op.responses ?? {}).map(([status, response]) => (
                <div key={status}><h4 className="font-semibold">{status} {response.description}</h4>{response.content != null && <JsonView value={response.content} />}</div>
              ))}
            </div>
          </details>
        )))}
    </div>
  );
}

function SpecEditor({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const { notify } = useApp();
  const { data } = useGet<SpecDetail>(`/specs/${id}`);
  const tabs = ["Viewer", "Edit", "Markdown"] as const;
  const [tab, setTab] = useState<(typeof tabs)[number]>("Viewer");
  const [draft, setDraft] = useState("");
  const [errors, setErrors] = useState<string[] | null>(null);
  useEffect(() => setDraft(data?.yaml ?? ""), [data?.yaml]);
  const validate = useAction(() => post<{ errors: string[] }>("/specs/validate", { content: draft }), (r) => setErrors(r.errors));
  const save = useAction(() => put(`/specs/${id}`, { content: draft }), () => { setErrors([]); notify("Document saved"); });
  const remove = useAction(() => del(`/specs/${id}`), onDeleted);
  if (!data) return <Card><Spinner /></Card>;

  return (
    <Card title={`${data.title} · v${data.version}`} actions={<>
      {["yaml", "json", "markdown", "schemas"].map((f) => <Button key={f} size="sm" onClick={() => download(`/specs/${id}/export?format=${f}`)}>{f}</Button>)}
      <Button size="icon" variant="ghost" aria-label="Delete document" onClick={() => remove.mutate(undefined)}><Trash2 className="h-4 w-4" /></Button>
    </>}>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "Viewer" && <Viewer spec={data} />}
      {tab === "Markdown" && <pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap rounded-md border bg-bg p-3 font-mono text-xs">{data.markdown}</pre>}
      {tab === "Edit" && (
        <>
          <Suspense fallback={<Spinner />}><CodeEditor language="yaml" height="60vh" value={draft} onChange={setDraft} /></Suspense>
          <div className="mt-2 flex gap-2">
            <Button busy={validate.isPending} onClick={() => validate.mutate(undefined)}>Validate</Button>
            <Button variant="primary" busy={save.isPending} disabled={draft === data.yaml} onClick={() => save.mutate(undefined)}>Save</Button>
          </div>
          {errors && (errors.length === 0 ? <p className="mt-2 text-ok">Valid OpenAPI document.</p> : <ul className="mt-2 list-disc pl-5 text-bad">{errors.map((e) => <li key={e}>{e}</li>)}</ul>)}
        </>
      )}
    </Card>
  );
}

function Studio() {
  const { projectId } = useApp();
  const specs = useProjectGet<{ id: number; title: string; version: number }[]>("/specs");
  const [selected, setSelected] = useState<number | null>(null);
  const create = useAction(() => post<{ id: number }>(`/projects/${projectId}/specs`), (spec) => setSelected(spec.id));
  const current = specs.data?.some((s) => s.id === selected) ? selected : specs.data?.[0]?.id;

  return (
    <>
      <div className="mb-3 flex flex-wrap gap-2">
        <Button variant="primary" busy={create.isPending} onClick={() => create.mutate(undefined)}>Generate from inventory</Button>
        {!!specs.data?.length && (
          <Select aria-label="Document version" className="w-auto" value={current ?? ""} onChange={(e) => setSelected(Number(e.target.value))}>
            {specs.data.map((s) => <option key={s.id} value={s.id}>{s.title} v{s.version}</option>)}
          </Select>
        )}
      </div>
      {current ? <SpecEditor key={current} id={current} onDeleted={() => setSelected(null)} /> : <Card><Empty title="No documents yet" /></Card>}
    </>
  );
}

export default function Documentation() {
  return (
    <>
      <PageHeader title="Documentation Studio" subtitle="OpenAPI 3, Markdown and JSON Schemas you can edit, validate and export." />
      <RequireProject><Studio /></RequireProject>
    </>
  );
}
