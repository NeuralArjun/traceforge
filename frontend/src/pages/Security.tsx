import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Empty, PageHeader, RequireProject, severityTone } from "@/components/shared";
import { Badge, Button, Card, Input, Select, Textarea } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { patch, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Finding } from "@/types";

function ManualScan({ title, endpoint, defaultName, hint }: { title: string; endpoint: string; defaultName: string; hint: string }) {
  const { projectId, notify } = useApp();
  const [filename, setFilename] = useState(defaultName);
  const [content, setContent] = useState("");
  const run = useAction(() => post<{ findings: number }>(`/projects/${projectId}/security/${endpoint}`, { filename, content }), (r) => notify(`${r.findings} finding(s)`));
  return (
    <Card title={title}>
      <p className="mb-2 text-xs text-muted">{hint}</p>
      <Input aria-label={`${title} file name`} value={filename} onChange={(e) => setFilename(e.target.value)} />
      <Textarea aria-label={`${title} content`} rows={4} className="mt-2" value={content} onChange={(e) => setContent(e.target.value)} placeholder="Paste file contents" />
      <Button className="mt-2" disabled={!content} busy={run.isPending} onClick={() => run.mutate(undefined)}>Scan</Button>
    </Card>
  );
}

function Center() {
  const { projectId, notify } = useApp();
  const findings = useProjectGet<Finding[]>("/security/findings");
  const sandbox = useGet<{ available: boolean; reason: string }>("/security/sandbox");
  const [filter, setFilter] = useState("open");
  const scan = useAction(() => post<{ requests: number; findings: number; new: number }>(`/projects/${projectId}/security/scan`), (r) =>
    notify(`Scanned ${r.requests} requests: ${r.findings} finding(s), ${r.new} new`));
  const update = useAction((v: { id: number; status: string }) => patch(`/findings/${v.id}`, { status: v.status }));
  const shown = findings.data?.filter((f) => !filter || f.status === filter) ?? [];

  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <Card title={`Findings (${shown.length})`} actions={<>
        <Select aria-label="Finding status" className="h-7 w-28 text-xs" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="open">Open</option><option value="resolved">Resolved</option><option value="ignored">Ignored</option><option value="">All</option>
        </Select>
        <Button size="sm" variant="primary" busy={scan.isPending} onClick={() => scan.mutate(undefined)}><ShieldCheck className="h-3.5 w-3.5" />Scan traffic and SDKs</Button>
      </>}>
        {!shown.length && <Empty title="No findings here"><p>Run a scan after capturing traffic.</p></Empty>}
        <ul className="divide-y">
          {shown.map((f) => (
            <li key={f.id} className="py-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={severityTone[f.severity]}>{f.severity}</Badge>
                <span className="min-w-0 flex-1 font-medium">{f.title}</span>
                <code className="text-xs text-muted">{f.evidence}</code>
                <Select aria-label={`Status of ${f.title}`} className="h-7 w-28 text-xs" value={f.status} onChange={(e) => update.mutate({ id: f.id, status: e.target.value })}>
                  <option value="open">open</option><option value="resolved">resolved</option><option value="ignored">ignored</option>
                </Select>
              </div>
              <p className="mt-1 text-xs text-muted">{f.detail}</p>
            </li>
          ))}
        </ul>
      </Card>
      <div className="flex flex-col gap-3">
        <Card title="Protections">
          <ul className="space-y-1 text-xs">
            <li><Badge tone="ok">on</Badge> Credentials redacted before storage and AI calls</li>
            <li><Badge tone="ok">on</Badge> Bodies encrypted at rest</li>
            <li><Badge tone="ok">on</Badge> Internal networks and metadata endpoints blocked</li>
            <li><Badge tone={sandbox.data?.available ? "ok" : "warn"}>{sandbox.data?.available ? "ready" : "unavailable"}</Badge> Code sandbox {sandbox.data?.reason}</li>
          </ul>
        </Card>
        <ManualScan title="Static code analysis" endpoint="code" defaultName="app.py" hint="Finds hardcoded secrets, unsafe deserialization, disabled TLS checks and plain HTTP." />
        <ManualScan title="Dependency scan" endpoint="dependencies" defaultName="requirements.txt" hint="Sends only package names and versions to the OSV database (requirements.txt or package.json)." />
      </div>
    </div>
  );
}

export default function Security() {
  return (
    <>
      <PageHeader title="Security Center" subtitle="Risks found in captured traffic, generated code and dependencies." />
      <RequireProject><Center /></RequireProject>
    </>
  );
}
