import { Activity, Boxes, CheckCircle2, FolderKanban, Route, ShieldAlert, XCircle, type LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Empty, formatTime, PageHeader } from "@/components/shared";
import { Button, Card, Spinner } from "@/components/ui";
import { useGet } from "@/hooks";
import { useApp } from "@/stores/app";
import type { AuditEvent, Capture, Project } from "@/types";

interface OverviewData {
  projects: number; endpoints: number; successful: number; failed: number; sdks: number; findings: number;
  recent_captures: Capture[]; recent_projects: Project[]; events: AuditEvent[];
  activity: { day: string; ok: number; failed: number }[];
}

function Stat({ label, value, icon: Icon, tone }: { label: string; value: number; icon: LucideIcon; tone: string }) {
  return (
    <Card className="flex items-center gap-3">
      <div className="flex items-center gap-3">
        <Icon className={`h-5 w-5 ${tone}`} aria-hidden />
        <div>
          <div className="text-2xl font-semibold tabular-nums">{value.toLocaleString()}</div>
          <div className="text-xs text-muted">{label}</div>
        </div>
      </div>
    </Card>
  );
}

export default function Overview() {
  const { data, isLoading, error } = useGet<OverviewData>("/overview", 15000);
  const { setProjectId } = useApp();
  if (isLoading) return <Spinner />;
  if (!data) return <Empty title="Could not load the overview"><p>{error?.message}</p></Empty>;

  return (
    <>
      <PageHeader title="Overview" subtitle="What TraceForge has observed and produced.">
        <Button asChild variant="primary"><Link to="/discovery">Start a discovery</Link></Button>
      </PageHeader>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Projects" value={data.projects} icon={FolderKanban} tone="text-accent" />
        <Stat label="Endpoints" value={data.endpoints} icon={Route} tone="text-info" />
        <Stat label="Successful requests" value={data.successful} icon={CheckCircle2} tone="text-ok" />
        <Stat label="Failed requests" value={data.failed} icon={XCircle} tone="text-bad" />
        <Stat label="SDKs generated" value={data.sdks} icon={Boxes} tone="text-info" />
        <Stat label="Open findings" value={data.findings} icon={ShieldAlert} tone="text-warn" />
      </div>
      <div className="mt-3 grid gap-3 lg:grid-cols-3">
        <Card title="Captured requests, last 14 days" className="lg:col-span-2">
          {data.successful + data.failed === 0 ? (
            <Empty title="No traffic yet"><p>Capture a site in API Discovery or import a HAR file.</p></Empty>
          ) : (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={data.activity}>
                <CartesianGrid stroke="var(--line)" vertical={false} />
                <XAxis dataKey="day" tickFormatter={(d: string) => d.slice(5)} stroke="var(--muted)" fontSize={11} />
                <YAxis allowDecimals={false} stroke="var(--muted)" fontSize={11} width={32} />
                <Tooltip contentStyle={{ background: "var(--raised)", border: "1px solid var(--line)" }} />
                <Bar dataKey="ok" name="Successful" stackId="a" fill="var(--ok)" />
                <Bar dataKey="failed" name="Failed" stackId="a" fill="var(--bad)" />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Card>
        <Card title="System events">
          <ul className="space-y-2 text-xs">
            {data.events.map((e) => (
              <li key={e.id} className="flex justify-between gap-2">
                <span className="truncate"><span className="font-mono text-accent">{e.action}</span> {e.detail}</span>
                <span className="shrink-0 text-muted">{formatTime(e.created_at)}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Recent capture sessions" className="lg:col-span-2">
          {data.recent_captures.length === 0 ? <Empty title="No captures yet" /> : (
            <ul className="divide-y">
              {data.recent_captures.map((c) => (
                <li key={c.id} className="flex flex-wrap justify-between gap-2 py-2">
                  <Link to="/inspector" className="hover:text-accent">{c.name}</Link>
                  <span className="text-xs text-muted">{c.project} · {c.source} · {formatTime(c.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Recent projects">
          {data.recent_projects.length === 0 ? <Empty title="No projects yet"><Link className="text-accent" to="/projects">Create one</Link></Empty> : (
            <ul className="divide-y">
              {data.recent_projects.map((p) => (
                <li key={p.id} className="flex items-center justify-between py-2">
                  <span>{p.name}</span>
                  <Button asChild size="sm" variant="ghost"><Link to="/explorer" onClick={() => setProjectId(p.id)}><Activity className="h-3.5 w-3.5" />Open</Link></Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
