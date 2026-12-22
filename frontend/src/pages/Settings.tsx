import { useState } from "react";
import { formatTime, PageHeader } from "@/components/shared";
import { Badge, Button, Card, Field, Input, Select, Spinner } from "@/components/ui";
import { useAction, useGet } from "@/hooks";
import { post, put } from "@/services/api";
import { useApp } from "@/stores/app";
import type { AuditEvent, Settings as SettingsData } from "@/types";

function Form({ data }: { data: SettingsData }) {
  const { notify, theme, toggleTheme } = useApp();
  const [provider, setProvider] = useState(data.ai_provider);
  const [model, setModel] = useState(data.ai_model);
  const [localOnly, setLocalOnly] = useState(data.local_only);
  const [retention, setRetention] = useState(String(data.retention_days));
  const [token, setToken] = useState("");
  const save = useAction(() => put("/settings", { ai_provider: provider, ai_model: model, local_only: localOnly, retention_days: Number(retention) || 0 }), () => notify("Settings saved"));
  const purge = useAction(() => post<{ removed: number }>("/settings/purge"), (r) => notify(`${r.removed} expired capture(s) deleted`));
  const issue = useAction(() => post<{ token: string }>("/auth/token"), (r) => setToken(r.token));

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card title="AI and privacy">
        <div className="flex flex-col gap-3">
          <Field label="Default provider">
            <Select value={provider} onChange={(e) => setProvider(e.target.value)}>
              <option value="builtin">Built-in analysis (no model)</option>
              {data.providers.map((p) => <option key={p.name} value={p.name}>{p.label}</option>)}
            </Select>
          </Field>
          <Field label="Default model" hint="Leave empty for the provider's default."><Input value={model} onChange={(e) => setModel(e.target.value)} placeholder={data.providers.find((p) => p.name === provider)?.default_model ?? ""} /></Field>
          <label className="flex items-center gap-2"><input type="checkbox" checked={localOnly || data.server.local_only_forced} disabled={data.server.local_only_forced} onChange={(e) => setLocalOnly(e.target.checked)} />Local-only mode: never send data to a cloud model</label>
          <Field label="Delete captures older than (days, 0 = keep)"><Input inputMode="numeric" value={retention} onChange={(e) => setRetention(e.target.value)} /></Field>
          <div className="flex gap-2">
            <Button variant="primary" busy={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>
            <Button busy={purge.isPending} disabled={!data.retention_days} onClick={() => purge.mutate(undefined)}>Purge expired now</Button>
          </div>
        </div>
      </Card>
      <Card title="Providers">
        <ul className="space-y-2">
          {data.providers.map((p) => (
            <li key={p.name} className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{p.label}</span><Badge tone={p.configured ? "ok" : "warn"}>{p.configured ? "configured" : "no key set"}</Badge>
              <code className="text-xs text-muted">{p.default_model}</code>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-muted">Claude: run <code>ant auth login</code> on the server, or set <code>ANTHROPIC_API_KEY</code> in <code>.env</code>. Ollama: run <code>ollama serve</code> and set <code>TRACEFORGE_OLLAMA_URL</code> if it is elsewhere. Keys are never sent to this page.</p>
      </Card>
      <Card title="Server">
        <dl className="grid grid-cols-2 gap-1 text-xs">
          <dt className="text-muted">Database</dt><dd>{data.server.database}</dd>
          <dt className="text-muted">Requests per minute per host</dt><dd>{data.server.requests_per_minute}</dd>
          <dt className="text-muted">Browser</dt><dd>{data.server.browser_headless ? "headless with live view" : "visible window"}</dd>
          <dt className="text-muted">Allowed local targets</dt><dd>{data.server.local_targets.join(", ") || "none"}</dd>
        </dl>
        <Button className="mt-3" onClick={toggleTheme}>Use {theme === "dark" ? "light" : "dark"} theme</Button>
      </Card>
      <Card title="API token">
        <p className="mb-2 text-xs text-muted">For exported automation scripts. Set it as <code>TRACEFORGE_TOKEN</code>. It expires with your session length.</p>
        <Button busy={issue.isPending} onClick={() => issue.mutate(undefined)}>Create token</Button>
        {token && <><Input readOnly aria-label="API token" className="mt-2 font-mono text-xs" value={token} onFocus={(e) => e.target.select()} /><Button size="sm" className="mt-1" onClick={() => void navigator.clipboard.writeText(token).then(() => notify("Copied"))}>Copy</Button></>}
      </Card>
    </div>
  );
}

export default function Settings() {
  const settings = useGet<SettingsData>("/settings");
  const audit = useGet<AuditEvent[]>("/audit?limit=100");
  return (
    <>
      <PageHeader title="Settings" subtitle="AI providers, privacy, retention and the audit trail." />
      {settings.data ? <Form data={settings.data} /> : <Spinner />}
      <Card title="Audit log" className="mt-3">
        <ul className="max-h-80 overflow-auto text-xs">
          {audit.data?.map((e) => (
            <li key={e.id} className="flex flex-wrap gap-2 border-b py-1"><span className="w-36 text-muted">{formatTime(e.created_at)}</span><code className="text-accent">{e.action}</code><span className="min-w-0 break-all">{e.detail}</span></li>
          ))}
        </ul>
      </Card>
    </>
  );
}
