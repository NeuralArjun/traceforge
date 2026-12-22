import { useVirtualizer } from "@tanstack/react-virtual";
import { Download, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, formatBytes, JsonView, MethodBadge, PageHeader, RequireProject, StatusBadge } from "@/components/shared";
import { Badge, Button, Card, cn, Input, Select, Spinner, Tabs } from "@/components/ui";
import { useGet, useProjectGet } from "@/hooks";
import { download } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Capture, TrafficDetail, TrafficRow } from "@/types";

const PAGE = 500;
const GRID = "grid grid-cols-[1.5rem_3.5rem_4rem_minmax(10rem,1fr)_4.5rem_4.5rem_8rem] items-center gap-2 px-2";
type Line = { kind: "group"; label: string; count: number } | { kind: "row"; row: TrafficRow };

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const { data } = useGet<TrafficDetail>(`/requests/${id}`);
  const tabs = ["Headers", "Request", "Response", "Preview"] as const;
  const [tab, setTab] = useState<(typeof tabs)[number]>("Headers");
  if (!data) return <Card><Spinner /></Card>;
  const headers = (all: Record<string, string>) => (
    <dl className="max-h-52 overflow-auto font-mono text-xs">
      {Object.entries(all).map(([k, v]) => <div key={k} className="break-all py-0.5"><dt className="inline text-info">{k}: </dt><dd className="inline">{v}</dd></div>)}
    </dl>
  );
  return (
    <Card title={<span className="inline-flex items-center gap-2"><MethodBadge method={data.method} /><StatusBadge status={data.status} />R{data.id}</span>}
      actions={<Button size="icon" variant="ghost" aria-label="Close details" onClick={onClose}><X className="h-4 w-4" /></Button>}>
      <p className="mb-2 break-all font-mono text-xs">{data.url}</p>
      <p className="mb-2 text-xs text-muted">
        {data.duration_ms} ms · {formatBytes(data.size)} · {data.content_type || "no content type"} · {data.resource_type}
        {data.initiator && ` · initiated by ${data.initiator}`} · {new Date(data.started_at).toLocaleTimeString()}
      </p>
      {data.failure && <p className="mb-2 text-bad">{data.failure}</p>}
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "Headers" && (<><h3 className="text-xs font-semibold">Request</h3>{headers(data.request_headers)}<h3 className="mt-3 text-xs font-semibold">Response</h3>{headers(data.response_headers)}</>)}
      {tab === "Request" && (<>
        {data.query.length > 0 && <JsonView value={Object.fromEntries(data.query)} className="mb-2" />}
        <JsonView value={data.request_body ?? ""} />
      </>)}
      {tab === "Response" && <JsonView value={data.response_body ?? ""} />}
      {tab === "Preview" && (data.content_type.includes("html")
        ? <iframe title="Response preview" sandbox="" srcDoc={data.response_body ?? ""} className="h-80 w-full rounded-md border bg-white" />
        : <JsonView value={data.response_body ?? ""} />)}
    </Card>
  );
}

function Traffic() {
  const { projectId } = useApp();
  const [params, setParams] = useSearchParams();
  const captures = useProjectGet<Capture[]>("/captures");
  const capture = params.get("capture") ?? "";
  const [q, setQ] = useState("");
  const [method, setMethod] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [sort, setSort] = useState("id");
  const [group, setGroup] = useState<"" | "host" | "status" | "resource_type">("");
  const [limit, setLimit] = useState(PAGE);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const selected = Number(params.get("request")) || null;
  const order = sort === "duration" || sort === "size" ? "desc" : "asc";
  const query = new URLSearchParams({ q, method, status, resource_type: type, sort, order, limit: String(Math.min(limit, 1000)) });
  if (capture) query.set("capture_id", capture);
  if (limit > 1000) query.set("offset", String(limit - 1000));
  const { data, isLoading } = useProjectGet<{ total: number; items: TrafficRow[] }>(`/requests?${query}`, 4000);
  const rows = data?.items ?? [];

  const lines = useMemo<Line[]>(() => {
    if (!group) return rows.map((row) => ({ kind: "row", row }));
    const groups = new Map<string, TrafficRow[]>();
    for (const row of rows) groups.set(String(row[group]), [...(groups.get(String(row[group])) ?? []), row]);
    return [...groups].flatMap(([label, items]) => [{ kind: "group" as const, label, count: items.length }, ...items.map((row) => ({ kind: "row" as const, row }))]);
  }, [rows, group]);

  const [start, span] = useMemo(() => {
    if (!rows.length) return [0, 1];
    const begins = rows.map((r) => Date.parse(r.started_at));
    const first = Math.min(...begins);
    const last = Math.max(...rows.map((r, i) => begins[i] + r.duration_ms));
    return [first, Math.max(last - first, 1)];
  }, [rows]);

  const scroller = useRef<HTMLDivElement>(null);
  const virtual = useVirtualizer({ count: lines.length, getScrollElement: () => scroller.current, estimateSize: () => 30, overscan: 15, initialRect: { width: 900, height: 600 } });
  const choose = (name: string, value: string) => setParams((p) => { if (value) p.set(name, value); else p.delete(name); return p; });
  const toggle = (id: number) => setPicked((all) => { const next = new Set(all); if (!next.delete(id)) next.add(id); return next; });
  const exportHar = () => {
    const out = new URLSearchParams();
    if (capture) out.set("capture_id", capture);
    if (picked.size) out.set("ids", [...picked].join(","));
    download(`/projects/${projectId}/har?${out}`);
  };

  return (
    <>
      <div className="mb-3 grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-7">
        <Input aria-label="Search URL and headers" placeholder="Search URL or header" className="col-span-2 xl:col-span-1" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select aria-label="Capture" value={capture} onChange={(e) => choose("capture", e.target.value)}>
          <option value="">All captures</option>
          {captures.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
        <Select aria-label="Method" value={method} onChange={(e) => setMethod(e.target.value)}>
          <option value="">All methods</option>{["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"].map((m) => <option key={m}>{m}</option>)}
        </Select>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option><option value="failed">Failures</option>{["2xx", "3xx", "4xx", "5xx"].map((s) => <option key={s}>{s}</option>)}
        </Select>
        <Select aria-label="Resource type" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">All types</option>{["fetch", "xhr", "document", "websocket", "script", "other"].map((t) => <option key={t}>{t}</option>)}
        </Select>
        <Select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="id">Sort: time</option><option value="duration">Sort: slowest</option><option value="size">Sort: largest</option><option value="status">Sort: status</option><option value="url">Sort: URL</option>
        </Select>
        <Select aria-label="Group by" value={group} onChange={(e) => setGroup(e.target.value as typeof group)}>
          <option value="">No grouping</option><option value="host">Group: host</option><option value="status">Group: status</option><option value="resource_type">Group: type</option>
        </Select>
      </div>
      <div className={cn("grid gap-3", selected && "xl:grid-cols-[minmax(0,1fr)_30rem]")}>
        <Card title={`${data?.total ?? 0} requests`} actions={<Button size="sm" disabled={!rows.length} onClick={exportHar}><Download className="h-3.5 w-3.5" />{picked.size ? `Export ${picked.size} selected` : "Export HAR"}</Button>}>
          {isLoading && <Spinner />}
          {!isLoading && !rows.length && <Empty title="No requests match" />}
          {!!rows.length && (
            <div className="overflow-x-auto">
              <div className="min-w-[46rem]">
                <div className={cn(GRID, "border-b pb-1 text-[11px] font-semibold uppercase text-muted")}>
                  <span /><span>Status</span><span>Method</span><span>URL</span><span>Time</span><span>Size</span><span>Timeline</span>
                </div>
                <div ref={scroller} className="h-[62vh] overflow-y-auto">
                  <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
                    {virtual.getVirtualItems().map((item) => {
                      const line = lines[item.index];
                      const style = { position: "absolute" as const, top: 0, left: 0, right: 0, height: item.size, transform: `translateY(${item.start}px)` };
                      if (line.kind === "group") return <div key={item.key} style={style} className="flex items-center gap-2 bg-raised px-2 text-xs font-semibold">{line.label} <Badge>{line.count}</Badge></div>;
                      const row = line.row;
                      const left = ((Date.parse(row.started_at) - start) / span) * 100;
                      return (
                        <div key={item.key} style={style} className={cn(GRID, "border-b text-xs hover:bg-raised", selected === row.id && "bg-raised", (row.status === 0 || row.status >= 400) && "text-bad")}>
                          <input type="checkbox" aria-label={`Select request ${row.id}`} checked={picked.has(row.id)} onChange={() => toggle(row.id)} />
                          <StatusBadge status={row.status} />
                          <MethodBadge method={row.method} />
                          <button type="button" className="truncate text-left font-mono" title={row.url} onClick={() => choose("request", String(row.id))}>
                            {row.duplicates > 1 && <Badge tone="warn" className="mr-1">×{row.duplicates}</Badge>}{row.url}
                          </button>
                          <span className="tabular-nums">{Math.round(row.duration_ms)} ms</span>
                          <span className="tabular-nums">{formatBytes(row.size)}</span>
                          <span className="relative h-2 rounded bg-bg" aria-hidden>
                            <span className="absolute h-2 rounded bg-info" style={{ left: `${Math.min(left, 98)}%`, width: `${Math.max((row.duration_ms / span) * 100, 2)}%`, maxWidth: `${100 - Math.min(left, 98)}%` }} />
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            </div>
          )}
          {data && data.total > limit && <Button size="sm" className="mt-2" onClick={() => setLimit(limit + PAGE)}>Load more</Button>}
        </Card>
        {selected && <Detail key={selected} id={selected} onClose={() => choose("request", "")} />}
      </div>
    </>
  );
}

export default function Inspector() {
  return (
    <>
      <PageHeader title="Network Inspector" subtitle="Every captured request, redacted. Red rows failed." />
      <RequireProject><Traffic /></RequireProject>
    </>
  );
}
