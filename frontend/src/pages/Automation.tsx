import { addEdge, Background, Controls, ReactFlow, useEdgesState, useNodesState, type Connection, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Download, Play, Trash2 } from "lucide-react";
import { useCallback, useState } from "react";
import { Empty, formatTime, PageHeader, RequireProject } from "@/components/shared";
import { Badge, Button, Card, Field, Input, Select, type Tone } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, download, post, put } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Run, Workflow } from "@/types";

type Data = { label: string; kind: string; config: Record<string, unknown> };
type N = Node<Data>;
const KINDS: Record<string, { label: string; fields: [string, string][] }> = {
  request: { label: "HTTP request", fields: [["method", "GET"], ["url", "https://…"], ["expect_status", "200"], ["body", "JSON body"]] },
  extract: { label: "Extract endpoints", fields: [] },
  openapi: { label: "Generate OpenAPI", fields: [] },
  sdk: { label: "Generate SDK", fields: [["language", "python"]] },
  scan: { label: "Security scan", fields: [] },
  compare: { label: "Compare last captures", fields: [["fail_on_breaking", "true to fail"]] },
  approval: { label: "Manual approval", fields: [["message", "What should be checked?"]] },
  delay: { label: "Wait", fields: [["seconds", "5"]] },
};
const tone: Record<string, Tone> = { succeeded: "ok", approved: "ok", failed: "bad", rejected: "bad", waiting: "warn", running: "info", interrupted: "warn" };

function toNodes(workflow?: Workflow): N[] {
  return (workflow?.nodes ?? []).map((n, i) => ({
    id: n.id, position: n.position ?? { x: 40, y: 40 + i * 90 },
    data: { label: KINDS[n.type]?.label ?? n.type, kind: n.type, config: n.config ?? {} },
  }));
}

function Runs({ workflowId }: { workflowId: number }) {
  const runs = useGet<Run[]>(`/automation/${workflowId}/runs`, 2000);
  const decide = useAction((v: { id: number; approve: boolean }) => post(`/automation/runs/${v.id}/decision`, { approve: v.approve }));
  return (
    <Card title="Run history">
      {!runs.data?.length && <p className="text-muted">Not run yet.</p>}
      <ul className="max-h-72 space-y-2 overflow-auto">
        {runs.data?.map((run) => (
          <li key={run.id} className="rounded-md border p-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={tone[run.status]}>{run.status}</Badge><span className="text-xs text-muted">#{run.id} · {formatTime(run.created_at)}</span>
              {run.status === "waiting" && (<span className="ml-auto flex gap-1">
                <Button size="sm" variant="primary" onClick={() => decide.mutate({ id: run.id, approve: true })}>Approve</Button>
                <Button size="sm" variant="danger" onClick={() => decide.mutate({ id: run.id, approve: false })}>Reject</Button>
              </span>)}
            </div>
            <ol className="mt-1 space-y-0.5 text-xs">{run.log.map((l, i) => <li key={i}><Badge tone={tone[l.status]}>{l.status}</Badge> {l.type}: {l.message}</li>)}</ol>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Builder({ workflow, onSaved, onDeleted }: { workflow?: Workflow; onSaved: (id: number) => void; onDeleted: () => void }) {
  const { projectId, notify } = useApp();
  const [nodes, setNodes, onNodesChange] = useNodesState<N>(toNodes(workflow));
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>((workflow?.edges ?? []).map((e) => ({ id: `${e.source}-${e.target}`, ...e })));
  const [name, setName] = useState(workflow?.name ?? "My workflow");
  const [interval, setInterval_] = useState(String(workflow?.interval_minutes ?? 0));
  const [selected, setSelected] = useState<string | null>(null);
  const current = nodes.find((n) => n.id === selected);
  const connect = useCallback((c: Connection) => setEdges((all) => addEdge(c, all)), [setEdges]);

  const add = (kind: string) => {
    const id = `${kind}-${Date.now().toString(36)}`;
    const last = nodes.at(-1);
    setNodes((all) => [...all, { id, position: { x: 40, y: last ? last.position.y + 90 : 40 }, data: { label: KINDS[kind].label, kind, config: {} } }]);
    if (last) setEdges((all) => [...all, { id: `${last.id}-${id}`, source: last.id, target: id }]);
    setSelected(id);
  };
  const setConfig = (key: string, value: string) =>
    setNodes((all) => all.map((n) => (n.id === selected ? { ...n, data: { ...n.data, config: { ...n.data.config, [key]: key === "fail_on_breaking" ? value === "true" : value } } } : n)));
  const removeNode = () => {
    setNodes((all) => all.filter((n) => n.id !== selected));
    setEdges((all) => all.filter((e) => e.source !== selected && e.target !== selected));
    setSelected(null);
  };

  const body = () => ({
    name, interval_minutes: Number(interval) || 0,
    nodes: nodes.map((n) => ({ id: n.id, type: n.data.kind, config: n.data.config, position: n.position })),
    edges: edges.map((e) => ({ source: e.source, target: e.target })),
  });
  const save = useAction(
    () => (workflow ? put<Workflow>(`/automation/${workflow.id}`, body()) : post<Workflow>(`/projects/${projectId}/automation`, body())),
    (saved) => { notify("Workflow saved"); onSaved(saved.id); },
  );
  const run = useAction(async () => {
    await put(`/automation/${workflow!.id}`, body());
    return post(`/automation/${workflow!.id}/run`);
  }, () => notify("Run started"));
  const remove = useAction(() => del(`/automation/${workflow!.id}`), onDeleted);

  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Card>
        <div className="mb-2 flex flex-wrap items-end gap-2">
          <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Repeat every (minutes, 0 = never)"><Input inputMode="numeric" value={interval} onChange={(e) => setInterval_(e.target.value)} /></Field>
          <Button variant="primary" disabled={!nodes.length} busy={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>
          {workflow && (<>
            <Button busy={run.isPending} onClick={() => run.mutate(undefined)}><Play className="h-3.5 w-3.5" />Run</Button>
            <Button onClick={() => download(`/automation/${workflow.id}/script`)}><Download className="h-3.5 w-3.5" />Script</Button>
            <Button size="icon" variant="ghost" aria-label="Delete workflow" onClick={() => remove.mutate(undefined)}><Trash2 className="h-4 w-4" /></Button>
          </>)}
        </div>
        <div className="mb-2 flex flex-wrap gap-1">{Object.entries(KINDS).map(([kind, k]) => <Button key={kind} size="sm" onClick={() => add(kind)}>+ {k.label}</Button>)}</div>
        <div className="h-[55vh] rounded-md border bg-bg">
          <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={connect}
            onNodeClick={(_, node) => setSelected(node.id)} fitView proOptions={{ hideAttribution: false }}>
            <Background /><Controls />
          </ReactFlow>
        </div>
      </Card>
      <div className="flex flex-col gap-3">
        <Card title={current ? current.data.label : "Node settings"}>
          {!current && <p className="text-muted">Select a node. Drag from a node's bottom handle to connect.</p>}
          {current && (
            <div className="flex flex-col gap-2">
              {KINDS[current.data.kind]?.fields.map(([key, hint]) => (
                <Field key={key} label={key}><Input placeholder={hint} value={String(current.data.config[key] ?? "")} onChange={(e) => setConfig(key, e.target.value)} /></Field>
              ))}
              <Field label="retries"><Input inputMode="numeric" placeholder="0" value={String(current.data.config.retries ?? "")} onChange={(e) => setConfig("retries", e.target.value)} /></Field>
              <Button size="sm" variant="danger" onClick={removeNode}>Remove node</Button>
            </div>
          )}
        </Card>
        {workflow ? <Runs workflowId={workflow.id} /> : <Card><p className="text-muted">Save the workflow to run it.</p></Card>}
      </div>
    </div>
  );
}

function Studio() {
  const workflows = useProjectGet<Workflow[]>("/automation");
  const [selected, setSelected] = useState<number | "new" | null>(null);
  if (!workflows.data) return <Empty title="Loading workflows" />;
  const current = selected === "new" ? undefined : workflows.data.find((w) => w.id === selected) ?? workflows.data[0];
  return (
    <>
      <div className="mb-3 flex flex-wrap gap-2">
        {!!workflows.data.length && (
          <Select aria-label="Workflow" className="w-64" value={current?.id ?? ""} onChange={(e) => setSelected(Number(e.target.value))}>
            {!current && <option value="">New workflow</option>}
            {workflows.data.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </Select>
        )}
        <Button onClick={() => setSelected("new")}>New workflow</Button>
      </div>
      <Builder key={current?.id ?? "new"} workflow={current} onSaved={setSelected} onDeleted={() => setSelected(null)} />
    </>
  );
}

export default function Automation() {
  return (
    <>
      <PageHeader title="Automation Studio" subtitle="Chain tasks, add approval checkpoints, and schedule only when you choose to." />
      <RequireProject><Studio /></RequireProject>
    </>
  );
}
