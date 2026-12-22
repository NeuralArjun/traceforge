import { useState } from "react";
import { Empty, formatTime, MethodBadge, PageHeader, RequireProject, severityTone } from "@/components/shared";
import { Badge, Button, Card, Field, Modal, Select } from "@/components/ui";
import { useAction, useProjectGet } from "@/hooks";
import { post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Capture, ChangeReport } from "@/types";

const LEVELS = ["Breaking", "Potentially breaking", "Minor", "Informational"];

function Report({ report, names }: { report: ChangeReport; names: Map<number, string> }) {
  const { notify } = useApp();
  const [confirm, setConfirm] = useState(false);
  const approve = useAction(() => post<{ regenerated: { language: string; version: string }[] }>(`/changes/${report.id}/approve`), (r) => {
    setConfirm(false);
    notify(r.regenerated.length ? `Regenerated ${r.regenerated.map((s) => `${s.language} ${s.version}`).join(", ")}` : "Approved. No SDKs to regenerate.");
  });
  const affected = (report.summary.affected_functions as string[] | undefined) ?? [];
  return (
    <Card title={`${names.get(report.base_capture_id) ?? report.base_capture_id} → ${names.get(report.head_capture_id) ?? report.head_capture_id}`}
      actions={report.approved ? <Badge tone="ok">approved</Badge> : <Button size="sm" variant="primary" onClick={() => setConfirm(true)}>Approve and regenerate SDKs</Button>}>
      <p className="mb-2 flex flex-wrap gap-1 text-xs">
        {LEVELS.map((level) => <Badge key={level} tone={severityTone[level]}>{level}: {String(report.summary[level] ?? 0)}</Badge>)}
        <span className="ml-auto text-muted">{formatTime(report.created_at)}</span>
      </p>
      {affected.length > 0 && <p className="mb-2 text-xs">SDK functions to review: {affected.map((f) => <code key={f} className="mr-1 rounded bg-raised px-1">{f}</code>)}</p>}
      {!report.changes.length && <Empty title="No differences observed" />}
      <ul className="divide-y">
        {report.changes.map((c, i) => (
          <li key={i} className="flex flex-wrap items-center gap-2 py-1.5">
            <Badge tone={severityTone[c.severity]}>{c.severity}</Badge><MethodBadge method={c.method} /><code className="text-xs">{c.path}</code>
            <span className="w-full text-xs md:w-auto">{c.detail}</span>
          </li>
        ))}
      </ul>
      <Modal open={confirm} onClose={() => setConfirm(false)} title="Regenerate SDKs?">
        <p>A new version of every SDK language in this project will be generated from the newer capture. Existing versions are kept.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setConfirm(false)}>Cancel</Button>
          <Button variant="primary" busy={approve.isPending} onClick={() => approve.mutate(undefined)}>Approve</Button>
        </div>
      </Modal>
    </Card>
  );
}

function Compare() {
  const { projectId } = useApp();
  const captures = useProjectGet<Capture[]>("/captures");
  const reports = useProjectGet<ChangeReport[]>("/changes");
  const [base, setBase] = useState("");
  const [head, setHead] = useState("");
  const run = useAction(() => post(`/projects/${projectId}/changes`, { base_capture_id: Number(base), head_capture_id: Number(head) }));
  const names = new Map(captures.data?.map((c) => [c.id, c.name]));
  const options = captures.data?.map((c) => <option key={c.id} value={c.id}>{c.name} ({formatTime(c.created_at)})</option>);

  return (
    <div className="space-y-3">
      <Card title="Compare two captures">
        <div className="grid items-end gap-2 md:grid-cols-[1fr_1fr_auto]">
          <Field label="Before"><Select value={base} onChange={(e) => setBase(e.target.value)}><option value="">Choose a capture</option>{options}</Select></Field>
          <Field label="After"><Select value={head} onChange={(e) => setHead(e.target.value)}><option value="">Choose a capture</option>{options}</Select></Field>
          <Button variant="primary" disabled={!base || !head || base === head} busy={run.isPending} onClick={() => run.mutate(undefined)}>Compare</Button>
        </div>
      </Card>
      {reports.data?.map((r) => <Report key={r.id} report={r} names={names} />)}
      {reports.data?.length === 0 && <Card><Empty title="No reports yet" /></Card>}
    </div>
  );
}

export default function Changes() {
  return (
    <>
      <PageHeader title="Change Intelligence" subtitle="What changed between captures, how risky it is, and which SDK functions are affected." />
      <RequireProject><Compare /></RequireProject>
    </>
  );
}
