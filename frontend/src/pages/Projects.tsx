import { Download, FolderGit2, Trash2 } from "lucide-react";
import { useState } from "react";
import { DomainManager } from "@/pages/Discovery";
import { Empty, formatBytes, PageHeader, RequireProject } from "@/components/shared";
import { Badge, Button, Card, Field, Input, Modal, Select } from "@/components/ui";
import { useAction, useGet, useProjectGet } from "@/hooks";
import { del, download, post } from "@/services/api";
import { useApp } from "@/stores/app";
import type { Project } from "@/types";

interface GitHubStatus { git: boolean; gh: boolean; authenticated: boolean; account: string; setup: string[] }
interface Preview { files: { path: string; bytes: number }[]; problems: { title: string }[] }

function GitHubPanel() {
  const { projectId, notify } = useApp();
  const status = useGet<GitHubStatus>("/github/status");
  const preview = useProjectGet<Preview>("/github/preview");
  const [repo, setRepo] = useState("");
  const [visibility, setVisibility] = useState("private");
  const [description, setDescription] = useState("");
  const [tag, setTag] = useState("");
  const [confirm, setConfirm] = useState(false);
  const publish = useAction(
    () => post<{ url: string }>(`/projects/${projectId}/github/publish`, { repo, visibility, description, tag, approved: true }),
    (result) => { setConfirm(false); notify(`Published to ${result.url || repo}`); },
  );
  const files = preview.data?.files ?? [];
  const problems = preview.data?.problems ?? [];

  return (
    <Card title={<span className="inline-flex items-center gap-2"><FolderGit2 className="h-4 w-4" />GitHub</span>}
      actions={status.data && <Badge tone={status.data.authenticated ? "ok" : "warn"}>{status.data.authenticated ? `Signed in ${status.data.account}` : "Not signed in"}</Badge>}>
      {status.data && !status.data.authenticated && (
        <ol className="mb-3 list-decimal space-y-1 pl-5 text-xs text-muted">{status.data.setup.map((s) => <li key={s}>{s}</li>)}</ol>
      )}
      <p className="mb-2 text-xs text-muted">Publishes generated SDKs and documentation only. Captures and HAR files are never included.</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label="Repository name"><Input value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="my-api-client" /></Field>
        <Field label="Visibility">
          <Select value={visibility} onChange={(e) => setVisibility(e.target.value)}><option value="private">Private</option><option value="public">Public</option></Select>
        </Field>
        <Field label="Description"><Input value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        <Field label="Release tag (optional)"><Input value={tag} onChange={(e) => setTag(e.target.value)} placeholder="v0.1.0" /></Field>
      </div>
      {problems.map((p) => <p key={p.title} className="mt-2 text-bad">{p.title}</p>)}
      <Button className="mt-3" variant="primary" disabled={!repo || !files.length || problems.length > 0 || !status.data?.authenticated} onClick={() => setConfirm(true)}>
        Review and publish
      </Button>
      {!files.length && <p className="mt-2 text-xs text-muted">Generate an SDK or documentation first.</p>}
      <Modal open={confirm} onClose={() => setConfirm(false)} title="Approve publishing">
        <p>Repository <strong>{repo}</strong>, visibility <Badge tone={visibility === "public" ? "warn" : "info"}>{visibility}</Badge>. These {files.length} files will be uploaded:</p>
        <ul className="my-3 max-h-60 overflow-auto rounded-md border bg-bg p-2 font-mono text-xs">
          {files.map((f) => <li key={f.path} className="flex justify-between gap-3"><span className="break-all">{f.path}</span><span className="text-muted">{formatBytes(f.bytes)}</span></li>)}
        </ul>
        <div className="flex justify-end gap-2">
          <Button onClick={() => setConfirm(false)}>Cancel</Button>
          <Button variant="primary" busy={publish.isPending} onClick={() => publish.mutate(undefined)}>Publish these files</Button>
        </div>
      </Modal>
    </Card>
  );
}

export default function Projects() {
  const { projectId, setProjectId, notify } = useApp();
  const projects = useGet<Project[]>("/projects");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [removing, setRemoving] = useState<Project | null>(null);
  const create = useAction(() => post<Project>("/projects", { name, description }), (project) => {
    setProjectId(project.id);
    setName("");
    setDescription("");
    notify("Project created");
  });
  const remove = useAction((id: number) => del(`/projects/${id}`), () => { setRemoving(null); notify("Project and its data deleted"); });

  return (
    <>
      <PageHeader title="Projects" subtitle="Each project has its own authorized domains, captures and outputs." />
      <div className="grid gap-3 lg:grid-cols-2">
        <Card title="Your projects">
          <p className="mb-2 text-xs text-muted">Exports are redacted but can still hold data from the analyzed site. Review a file before sharing it.</p>
          {projects.data?.length === 0 && <Empty title="No projects yet"><p>Create your first project.</p></Empty>}
          <ul className="divide-y">
            {projects.data?.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-2 py-2">
                <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setProjectId(p.id)}>
                  <span className={p.id === projectId ? "font-semibold text-accent" : "font-medium"}>{p.name}</span>
                  <span className="block truncate text-xs text-muted">{p.endpoints} endpoints · {p.captures} captures {p.description && `· ${p.description}`}</span>
                </button>
                <Button size="sm" variant="ghost" onClick={() => download(`/projects/${p.id}/export`)}><Download className="h-3.5 w-3.5" />Export</Button>
                <Button size="icon" variant="ghost" aria-label={`Delete ${p.name}`} onClick={() => setRemoving(p)}><Trash2 className="h-4 w-4 text-bad" /></Button>
              </li>
            ))}
          </ul>
          <form className="mt-4 flex flex-col gap-2 border-t pt-3" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined); }}>
            <Field label="New project name"><Input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <Field label="Description"><Input maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
            <Button type="submit" variant="primary" busy={create.isPending}>Create project</Button>
          </form>
        </Card>
        <div className="flex flex-col gap-3">
          <RequireProject>
            <DomainManager />
            <GitHubPanel />
          </RequireProject>
        </div>
      </div>
      <Modal open={!!removing} onClose={() => setRemoving(null)} title={`Delete ${removing?.name}?`}>
        <p>This permanently deletes its captures, endpoints, findings, conversations and generated SDKs. It cannot be undone.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={() => setRemoving(null)}>Keep it</Button>
          <Button variant="danger" busy={remove.isPending} onClick={() => removing && remove.mutate(removing.id)}>Delete permanently</Button>
        </div>
      </Modal>
    </>
  );
}
