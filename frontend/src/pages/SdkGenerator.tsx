import { Download, Play, Trash2 } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { Empty, formatTime, PageHeader, RequireProject } from "@/components/shared";
import { Badge, Button, Card, cn, Modal, Select, Spinner } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, download, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Sdk } from "@/types";

const CodeEditor = lazy(() => import("@/components/CodeEditor"));
const LANGUAGE: Record<string, string> = {
  py: "python", js: "javascript", ts: "typescript", go: "go", java: "java", cs: "csharp", php: "php", rb: "ruby",
  ps1: "powershell", psm1: "powershell", psd1: "powershell", json: "json", md: "markdown", xml: "xml", toml: "ini",
};

function Sandbox({ sdk, onClose }: { sdk: Sdk; onClose: () => void }) {
  const status = useGet<{ available: boolean; reason: string }>("/security/sandbox");
  const [network, setNetwork] = useState(false);
  const run = useAction(() => post<{ ran: boolean; passed: boolean; output: string }>(`/sdks/${sdk.id}/sandbox`, { approved: true, allow_network: network }));
  return (
    <Modal open onClose={onClose} title={`Run ${sdk.language} tests in the sandbox`}>
      <p className="text-sm">Tests run in a disposable Docker container: read-only source, no privileges, limited memory, CPU and time. Network is off unless you allow it.</p>
      {status.data && !status.data.available && <p className="mt-2 text-warn">{status.data.reason} Generated code is never run directly on your machine.</p>}
      <label className="mt-3 flex items-center gap-2 text-xs"><input type="checkbox" checked={network} onChange={(e) => setNetwork(e.target.checked)} />Allow network access for this run</label>
      <div className="mt-3 flex justify-end gap-2">
        <Button onClick={onClose}>Close</Button>
        <Button variant="primary" busy={run.isPending} disabled={!status.data?.available} onClick={() => run.mutate(undefined)}>Approve and run</Button>
      </div>
      {run.data && (
        <>
          <p className="mt-3"><Badge tone={run.data.passed ? "ok" : "bad"}>{!run.data.ran ? "Not run" : run.data.passed ? "Passed" : "Failed"}</Badge></p>
          <pre className="mt-2 max-h-60 overflow-auto rounded-md border bg-bg p-2 font-mono text-[11px]">{run.data.output}</pre>
        </>
      )}
    </Modal>
  );
}

function Files({ sdk }: { sdk: Sdk }) {
  const { data, error } = useGet<Record<string, string>>(`/sdks/${sdk.id}/files`);
  const [chosen, setChosen] = useState("");
  const [running, setRunning] = useState(false);
  if (error) return <Card><p className="text-bad">{error.message}</p></Card>;
  if (!data) return <Card><Spinner /></Card>;
  const names = Object.keys(data);
  const file = chosen && data[chosen] !== undefined ? chosen : names.find((n) => /client\.(py|js|ts|go|java|cs|php|rb)$|\.psm1$/i.test(n)) ?? names[0];
  return (
    <Card title={`${sdk.language} ${sdk.version}`} actions={<>
      <Button size="sm" onClick={() => setRunning(true)}><Play className="h-3.5 w-3.5" />Run tests</Button>
      <Button size="sm" onClick={() => download(`/sdks/${sdk.id}/download?file=${encodeURIComponent(file)}`)}>Download file</Button>
      <Button size="sm" variant="primary" onClick={() => download(`/sdks/${sdk.id}/download`)}><Download className="h-3.5 w-3.5" />ZIP</Button>
    </>}>
      <div className="grid gap-2 md:grid-cols-[14rem_minmax(0,1fr)]">
        <ul className="max-h-[60vh] overflow-auto font-mono text-xs">
          {names.map((n) => <li key={n}><button type="button" className={cn("w-full truncate rounded px-2 py-1 text-left hover:bg-raised", n === file && "bg-raised text-accent")} title={n} onClick={() => setChosen(n)}>{n}</button></li>)}
        </ul>
        <Suspense fallback={<Spinner />}>
          <CodeEditor height="60vh" language={LANGUAGE[file.split(".").pop() ?? ""] ?? "plaintext"} value={data[file]} />
        </Suspense>
      </div>
      {running && <Sandbox sdk={sdk} onClose={() => setRunning(false)} />}
    </Card>
  );
}

function Factory() {
  const { projectId, notify } = useApp();
  const languages = useGet<string[]>("/sdk/languages");
  const sdks = useProjectGet<Sdk[]>("/sdks");
  const [language, setLanguage] = useState("python");
  const [selected, setSelected] = useState<number | null>(null);
  const create = useAction(
    () => post<Sdk & { skipped_hosts: string[] }>(`/projects/${projectId}/sdks`, { language }),
    (sdk) => {
      setSelected(sdk.id);
      notify(sdk.skipped_hosts.length ? `Generated. Skipped other hosts: ${sdk.skipped_hosts.join(", ")}` : "SDK generated");
    },
  );
  const remove = useAction((id: number) => del(`/sdks/${id}`), () => setSelected(null));
  const current = sdks.data?.find((s) => s.id === selected) ?? sdks.data?.[0];

  return (
    <div className="grid gap-3 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <Card title="Generate">
        <div className="flex gap-2">
          <Select aria-label="Language" value={language} onChange={(e) => setLanguage(e.target.value)}>
            {languages.data?.map((l) => <option key={l}>{l}</option>)}
          </Select>
          <Button variant="primary" busy={create.isPending} onClick={() => create.mutate(undefined)}>Generate</Button>
        </div>
        <ul className="mt-3 divide-y">
          {sdks.data?.map((s) => (
            <li key={s.id} className="flex items-center gap-1 py-1.5">
              <button type="button" className={cn("min-w-0 flex-1 text-left", current?.id === s.id && "text-accent")} onClick={() => setSelected(s.id)}>
                <span className="font-medium">{s.language}</span> <span className="text-xs">{s.version}</span>
                <span className="block text-xs text-muted">{s.operations.length} operations · {formatTime(s.created_at)}</span>
              </button>
              <Button size="icon" variant="ghost" aria-label={`Delete ${s.language} ${s.version}`} onClick={() => remove.mutate(s.id)}><Trash2 className="h-4 w-4" /></Button>
            </li>
          ))}
        </ul>
      </Card>
      {current ? <Files key={current.id} sdk={current} /> : <Card><Empty title="No SDKs yet"><p>Pick a language and generate.</p></Empty></Card>}
    </div>
  );
}

export default function SdkGenerator() {
  return (
    <>
      <PageHeader title="SDK Factory" subtitle="Typed clients with tests, built from the observed inventory. No captured credentials are included." />
      <RequireProject><Factory /></RequireProject>
    </>
  );
}
