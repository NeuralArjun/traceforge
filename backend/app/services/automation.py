"""Workflow runner: ordered nodes, retries, approval checkpoints and opt-in scheduling."""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from app.database.db import session_scope
from app.engines.diff import compare, summarize
from app.engines.extract import extract
from app.engines.scan import scan_traffic
from app.generators.openapi import build_openapi
from app.generators.sdk import LANGUAGES, generate, write_files
from app.models.models import (AuditEvent, AuthorizedDomain, CaptureSession, ChangeReport, Finding, Project, Request,
                               SDK, Spec, Workflow, WorkflowRun, utcnow)
from app.security.netguard import DESTRUCTIVE_METHODS
from app.services.capture import capture_rows, project_endpoints, rebuild_inventory

log = logging.getLogger(__name__)
NODE_TYPES = ("request", "extract", "openapi", "sdk", "scan", "compare", "approval", "delay")
_tasks: set[asyncio.Task] = set()


def order_nodes(nodes: list[dict], edges: list[dict]) -> list[str]:
    """Topological order; ties keep the order in which nodes were added."""
    ids = [n["id"] for n in nodes]
    if len(set(ids)) != len(ids):
        raise ValueError("Node ids must be unique")
    if unknown := [n["type"] for n in nodes if n["type"] not in NODE_TYPES]:
        raise ValueError(f"Unknown node type: {unknown[0]}")
    incoming = {i: 0 for i in ids}
    for edge in edges:
        if edge["source"] not in incoming or edge["target"] not in incoming:
            raise ValueError("A connection points to a missing node")
        incoming[edge["target"]] += 1
    ready, result = [i for i in ids if not incoming[i]], []
    while ready:
        current = ready.pop(0)
        result.append(current)
        for edge in edges:
            if edge["source"] == current:
                incoming[edge["target"]] -= 1
                if not incoming[edge["target"]]:
                    ready.append(edge["target"])
    if len(result) != len(ids):
        raise ValueError("The workflow contains a loop")
    return result


def store_findings(db, project_id: int, findings: list[dict], replace_rules: bool = True) -> int:
    existing = {(f.rule, f.title, f.evidence): f for f in db.scalars(select(Finding).where(Finding.project_id == project_id))}
    added = 0
    for item in findings:
        if (item["rule"], item["title"], item["evidence"]) not in existing:
            db.add(Finding(project_id=project_id, **item))
            added += 1
    return added


async def run_node(project_id: int, node: dict, approved: bool) -> str:
    config, kind = node.get("config") or {}, node["type"]
    if kind == "delay":
        seconds = min(max(float(config.get("seconds", 1)), 0), 3600)
        await asyncio.sleep(seconds)
        return f"Waited {seconds:g}s"
    if kind == "request":
        from app.services import playground

        method = str(config.get("method", "GET")).upper()
        if method in DESTRUCTIVE_METHODS and not approved:
            raise PermissionError(f"{method} needs an approval node earlier in the workflow")
        with session_scope() as db:
            domains = list(db.scalars(select(AuthorizedDomain).where(AuthorizedDomain.project_id == project_id)))
        definition = {"method": method, "url": str(config.get("url", "")), "body": config.get("body"),
                      "assertions": [{"type": "status", "expected": config.get("expect_status", 200)}]}
        response = await playground.send(definition, {}, set(), domains, confirm=approved)
        if not response["passed"]:
            raise RuntimeError(f"{method} returned {response['status']}")
        return f"{method} returned {response['status']} in {response['duration_ms']} ms"
    with session_scope() as db:
        project = db.get(Project, project_id)
        if kind == "extract":
            return f"Inventory has {len(rebuild_inventory(db, project_id))} endpoints"
        if kind == "openapi":
            document = build_openapi(project.name, project_endpoints(db, project_id))
            db.add(Spec(project_id=project_id, title=f"{project.name} API", content=document))
            return f"Saved an OpenAPI document with {len(document['paths'])} paths"
        if kind == "sdk":
            language = config.get("language", "python")
            if language not in LANGUAGES:
                raise ValueError(f"Unsupported language {language}")
            files, ir = generate(project.name, project_endpoints(db, project_id), language)
            record = SDK(project_id=project_id, language=language, path="", operations=[o["name"] for o in ir["operations"]])
            db.add(record)
            db.flush()
            from app.core.config import get_settings

            folder = get_settings().generated_dir / f"project-{project_id}" / f"{language}-{record.id}"
            write_files(folder, files)
            record.path = str(folder)
            return f"Generated a {language} SDK ({len(files)} files)"
        if kind == "scan":
            requests = db.scalars(select(Request).join(CaptureSession).where(CaptureSession.project_id == project_id)).unique()
            findings = scan_traffic(list(requests))
            return f"{len(findings)} finding(s), {store_findings(db, project_id, findings)} new"
        if kind == "compare":
            captures = list(db.scalars(select(CaptureSession.id).where(
                CaptureSession.project_id == project_id).order_by(CaptureSession.id.desc()).limit(2)))
            if len(captures) < 2:
                raise ValueError("Two captures are needed to compare")
            head, base = captures
            changes = compare(extract(capture_rows(db, [base])), extract(capture_rows(db, [head])))
            db.add(ChangeReport(project_id=project_id, base_capture_id=base, head_capture_id=head,
                                changes=changes, summary=summarize(changes)))
            if config.get("fail_on_breaking") and any(c["severity"] == "Breaking" for c in changes):
                raise RuntimeError("Breaking changes detected")
            return f"{len(changes)} change(s) between captures {base} and {head}"
    raise ValueError(f"Unknown node type: {kind}")


def _entry(node: dict | None, status: str, message: str) -> dict:
    return {"node": node["id"] if node else "", "type": node["type"] if node else "", "status": status,
            "message": message, "at": utcnow().isoformat() + "Z"}


async def execute(run_id: int) -> None:
    """Run pending nodes until done, failed or waiting for approval."""
    while True:
        with session_scope() as db:
            run = db.get(WorkflowRun, run_id)
            if run is None or run.status != "running":
                return
            workflow = db.get(Workflow, run.workflow_id)
            if not run.pending:
                run.status = "succeeded"
                return
            node = next((n for n in workflow.nodes if n["id"] == run.pending[0]), None)
            if node is None:
                run.status = "failed"
                run.log = [*run.log, _entry(None, "failed", "The workflow changed while running")]
                return
            project_id, approved = workflow.project_id, bool(run.context.get("approved"))
            if node["type"] == "approval":
                run.status = "waiting"
                message = (node.get("config") or {}).get("message", "Approval required to continue")
                run.log = [*run.log, _entry(node, "waiting", message)]
                return
        retries = min(max(int((node.get("config") or {}).get("retries", 0)), 0), 5)
        for attempt in range(retries + 1):
            try:
                message, status = await run_node(project_id, node, approved), "succeeded"
                break
            except Exception as exc:  # every failure belongs in the run log
                log.warning("Workflow node %s failed: %s", node["type"], exc)
                message, status = str(exc)[:300], "failed"
                if attempt < retries:
                    await asyncio.sleep(2**attempt)
        with session_scope() as db:
            run = db.get(WorkflowRun, run_id)
            run.log = [*run.log, _entry(node, status, message)]
            if status == "failed":
                run.status = "failed"
                return
            run.pending = run.pending[1:]


def launch(run_id: int) -> None:
    task = asyncio.create_task(execute(run_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def start_run(db, workflow: Workflow) -> WorkflowRun:
    run = WorkflowRun(workflow_id=workflow.id, pending=order_nodes(workflow.nodes, workflow.edges))
    db.add(run)
    db.flush()
    return run


def decide(db, run: WorkflowRun, approve: bool) -> None:
    node = {"id": run.pending[0], "type": "approval"}
    run.log = [*run.log, _entry(node, "approved" if approve else "rejected", "Decided by the user")]
    if approve:
        run.status, run.pending, run.context = "running", run.pending[1:], {**run.context, "approved": True}
    else:
        run.status = "rejected"


async def scheduler() -> None:
    """Only workflows whose interval the user set explicitly are started."""
    while True:
        await asyncio.sleep(30)
        try:
            due = []
            with session_scope() as db:
                for workflow in db.scalars(select(Workflow).where(Workflow.interval_minutes > 0)):
                    last = workflow.last_scheduled_at
                    if last is None or utcnow() - last >= timedelta(minutes=workflow.interval_minutes):
                        workflow.last_scheduled_at = utcnow()
                        due.append(start_run(db, workflow).id)
                        db.add(AuditEvent(project_id=workflow.project_id, action="workflow.scheduled", detail=workflow.name))
            for run_id in due:
                launch(run_id)
        except Exception:
            log.exception("Scheduler pass failed")


def export_script(workflow: Workflow) -> str:
    return f'''"""Trigger the TraceForge workflow {workflow.id} and wait for it.

Set TRACEFORGE_URL and TRACEFORGE_TOKEN (Settings > API token).
"""
import os
import sys
import time

import httpx

base = os.environ.get("TRACEFORGE_URL", "http://127.0.0.1:8000")
headers = {{"Authorization": "Bearer " + os.environ["TRACEFORGE_TOKEN"]}}

with httpx.Client(base_url=base, headers=headers, timeout=60) as client:
    run = client.post("/api/automation/{workflow.id}/run").raise_for_status().json()
    while run["status"] == "running":
        time.sleep(2)
        run = client.get(f"/api/automation/runs/{{run['id']}}").raise_for_status().json()
    for entry in run["log"]:
        print(entry["status"], entry["type"], entry["message"])
    if run["status"] == "waiting":
        print("Waiting for approval in TraceForge")
    sys.exit(0 if run["status"] == "succeeded" else 1)
'''
