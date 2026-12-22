import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Empty, JsonView, MethodBadge, PageHeader, RequireProject, RichText, StatusBadge } from "@/components/shared";
import { Badge, Button, Card, cn, Input, Spinner } from "@/components/ui";
import { useGet, useProjectGet } from "@/hooks";
import type { Endpoint, RequestDefinition } from "@/types";

function Detail({ id }: { id: number }) {
  const { data } = useGet<Endpoint>(`/endpoints/${id}`);
  const navigate = useNavigate();
  if (!data) return <Card><Spinner /></Card>;

  const tryIt = () => {
    const path = data.path_template.replace(/\{(\w+)\}/g, (_, name) => String(data.params.find((p) => p.name === name)?.example ?? `{{${name}}}`));
    const definition: RequestDefinition = {
      method: data.method, url: `${data.scheme}://${data.host}${path}`,
      query: data.params.filter((p) => p.in === "query").map((p) => [p.name, String(p.example ?? "")]),
      headers: [], body: data.request_schema ? "{}" : null,
      auth: data.auth.length ? { type: "bearer", token: "{{token}}" } : {}, assertions: [],
    };
    navigate("/playground", { state: definition });
  };

  return (
    <Card title={<span className="inline-flex flex-wrap items-center gap-2"><MethodBadge method={data.method} /><code className="break-all">{data.path_template}</code></span>}
      actions={<Button size="sm" variant="primary" onClick={tryIt}>Open in Playground</Button>}>
      <RichText text={data.explanation ?? ""} />
      <div className="mt-3 flex flex-wrap items-center gap-1">
        {data.statuses.map((s) => <StatusBadge key={s} status={s} />)}
        {data.auth.map((a) => <Badge key={a} tone="warn">{a}</Badge>)}
        {data.pagination && <Badge tone="info">{data.pagination.style} pagination</Badge>}
        {data.rate_limit && <Badge>rate limited</Badge>}
      </div>
      {data.params.length > 0 && (
        <table className="mt-3 w-full text-left text-xs">
          <thead className="text-muted"><tr><th className="py-1">Parameter</th><th>In</th><th>Type</th><th>Required</th></tr></thead>
          <tbody>
            {data.params.map((p) => <tr key={`${p.in}.${p.name}`} className="border-t"><td className="py-1 font-mono">{p.name}</td><td>{p.in}</td><td>{p.schema.type ?? "any"}</td><td>{p.required ? "yes" : "no"}</td></tr>)}
          </tbody>
        </table>
      )}
      {data.request_schema && (<><h3 className="mb-1 mt-4 text-xs font-semibold">Request schema</h3><JsonView value={data.request_schema} /></>)}
      {Object.entries(data.response_schemas).map(([status, schema]) => (
        <details key={status} className="mt-3" open={status.startsWith("2")}>
          <summary className="text-xs font-semibold">Response {status} schema</summary>
          <JsonView value={schema} />
        </details>
      ))}
      <p className="mt-3 text-xs text-muted">
        Evidence: {data.sample_request_ids.map((r) => <Link key={r} className="mr-2 text-accent" to={`/inspector?request=${r}`}>R{r}</Link>)}
      </p>
    </Card>
  );
}

function Inventory() {
  const { data, isLoading } = useProjectGet<Endpoint[]>("/endpoints");
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState("");
  if (isLoading) return <Spinner />;
  if (!data?.length) {
    return <Empty title="No endpoints yet"><Button asChild variant="primary"><Link to="/discovery">Capture some traffic</Link></Button></Empty>;
  }
  const shown = data.filter((e) => `${e.method} ${e.host}${e.path_template}`.toLowerCase().includes(filter.toLowerCase()));
  const categories = [...new Set(shown.map((e) => e.category))].sort();
  const selected = Number(params.get("endpoint")) || shown[0]?.id;

  return (
    <div className="grid gap-3 lg:grid-cols-[24rem_minmax(0,1fr)]">
      <Card title={`${data.length} endpoints`}>
        <Input aria-label="Filter endpoints" placeholder="Filter" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <div className="mt-2 max-h-[65vh] overflow-auto">
          {categories.map((category) => (
            <div key={category}>
              <h3 className="mt-2 text-[11px] font-semibold uppercase text-muted">{category}</h3>
              {shown.filter((e) => e.category === category).map((e) => (
                <button key={e.id} type="button" onClick={() => setParams({ endpoint: String(e.id) })}
                  className={cn("flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-raised", selected === e.id && "bg-raised")}>
                  <MethodBadge method={e.method} /><span className="truncate font-mono text-xs" title={`${e.host}${e.path_template}`}>{e.path_template}</span>
                  <span className="ml-auto text-[11px] text-muted">{e.hits}</span>
                </button>
              ))}
            </div>
          ))}
          {!shown.length && <p className="p-2 text-muted">Nothing matches.</p>}
        </div>
      </Card>
      {selected ? <Detail key={selected} id={selected} /> : null}
    </div>
  );
}

export default function Explorer() {
  return (
    <>
      <PageHeader title="API Explorer" subtitle="The deduplicated inventory with inferred schemas, auth and pagination." />
      <RequireProject><Inventory /></RequireProject>
    </>
  );
}
