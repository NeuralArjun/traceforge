"""AI engineer and assistant, SDK factory and documentation studio."""

import json
from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete, func, select

from app.ai import engineer
from app.ai.providers import get_provider
from app.api.deps import DB, CurrentUser, OwnedProject, audit, owned, user_settings
from app.core.config import get_settings
from app.generators.openapi import build_openapi, to_markdown, to_yaml, validate_openapi
from app.generators.sdk import LANGUAGES, generate, write_files, zip_bytes
from app.models import models as m
from app.schemas.schemas import ChatIn, SDKIn, SpecIn, SpecUpdate
from app.services.capture import project_endpoints

router = APIRouter(prefix="/api")


@router.get("/ai/providers/{name}/models", tags=["ai"])
async def models(name: str, user: CurrentUser, db: DB):
    provider = get_provider(name, user_settings(db, user.id)["local_only"])
    return {"models": await provider.list_models(), "default": provider.default_model()}


@router.get("/projects/{project_id}/ai/analysis", tags=["ai"])
def analysis(project: OwnedProject, db: DB):
    return engineer.static_analysis(project_endpoints(db, project.id))


@router.get("/projects/{project_id}/ai/usage", tags=["ai"])
def usage(project: OwnedProject, db: DB):
    rows = db.execute(select(m.AIUsage.provider, m.AIUsage.model, func.count(), func.sum(m.AIUsage.input_tokens),
                             func.sum(m.AIUsage.output_tokens))
                      .where(m.AIUsage.project_id == project.id).group_by(m.AIUsage.provider, m.AIUsage.model))
    return [{"provider": p, "model": mod, "calls": c, "input_tokens": i, "output_tokens": o} for p, mod, c, i, o in rows]


@router.get("/projects/{project_id}/ai/sessions", tags=["ai"])
def chat_sessions(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.AISession).where(m.AISession.project_id == project.id).order_by(m.AISession.id.desc()))
    return [r.as_dict() for r in rows]


@router.get("/ai/sessions/{session_id}", tags=["ai"])
def chat_history(session_id: int, user: CurrentUser, db: DB):
    owned(db, m.AISession, session_id, user)
    rows = db.scalars(select(m.AIMessage).where(m.AIMessage.session_id == session_id).order_by(m.AIMessage.id))
    return [r.as_dict() for r in rows]


@router.delete("/ai/sessions/{session_id}", tags=["ai"], status_code=204)
def delete_chat(session_id: int, user: CurrentUser, db: DB):
    owned(db, m.AISession, session_id, user)
    db.execute(delete(m.AISession).where(m.AISession.id == session_id))
    db.commit()


@router.post("/projects/{project_id}/ai/chat", tags=["ai"])
async def chat(data: ChatIn, project: OwnedProject, user: CurrentUser, db: DB):
    if data.session_id:
        session = owned(db, m.AISession, data.session_id, user)
        if session.project_id != project.id:
            raise HTTPException(404, "Conversation not found")
    else:
        session = m.AISession(project_id=project.id, title=data.message[:80], provider=data.provider, model=data.model)
        db.add(session)
        db.flush()
    previous = db.scalars(select(m.AIMessage).where(m.AIMessage.session_id == session.id).order_by(m.AIMessage.id))
    history = [{"role": r.role, "content": r.content} for r in previous]
    history.append({"role": "user", "content": data.message})
    text, model = await engineer.answer(db, project.id, history, data.provider, data.model,
                                        user_settings(db, user.id)["local_only"])
    citations = engineer.citations_in(text, db, project.id, project_endpoints(db, project.id))
    db.add(m.AIMessage(session_id=session.id, role="user", content=data.message))
    reply = m.AIMessage(session_id=session.id, role="assistant", content=text, citations=citations)
    db.add(reply)
    db.commit()
    return {"session_id": session.id, "model": model, "message": reply.as_dict()}


# ---------------------------------------------------------------- SDK factory

def _sdk_files(sdk: m.SDK) -> dict[str, str]:
    root = Path(sdk.path)
    if not sdk.path or not root.is_dir():
        raise HTTPException(410, "The generated files are no longer on disk; generate again")
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts
            and not {"node_modules", "out", "bin", "obj"} & set(p.relative_to(root).parts)}


@router.get("/sdk/languages", tags=["sdk"])
def languages():
    return list(LANGUAGES)


@router.post("/projects/{project_id}/sdks", tags=["sdk"], status_code=201)
def generate_sdk(data: SDKIn, project: OwnedProject, user: CurrentUser, db: DB):
    files, ir = generate(project.name, project_endpoints(db, project.id), data.language, data.host)
    previous = db.scalar(select(func.count(m.SDK.id)).where(m.SDK.project_id == project.id, m.SDK.language == data.language))
    record = m.SDK(project_id=project.id, language=data.language, path="", version=f"0.{previous + 1}.0",
                   operations=[o["name"] for o in ir["operations"]])
    db.add(record)
    db.flush()
    folder = get_settings().generated_dir / f"project-{project.id}" / f"{data.language}-{record.id}"
    write_files(folder, files)
    record.path = str(folder)
    audit(db, user.id, "sdk.generate", project.id, data.language)
    db.commit()
    return {**record.as_dict("path"), "files": sorted(files), "skipped_hosts": ir["skipped_hosts"]}


@router.get("/projects/{project_id}/sdks", tags=["sdk"])
def list_sdks(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.SDK).where(m.SDK.project_id == project.id).order_by(m.SDK.id.desc()))
    return [r.as_dict("path") for r in rows]


@router.get("/sdks/{sdk_id}/files", tags=["sdk"])
def sdk_files(sdk_id: int, user: CurrentUser, db: DB):
    return _sdk_files(owned(db, m.SDK, sdk_id, user))


@router.get("/sdks/{sdk_id}/download", tags=["sdk"])
def download_sdk(sdk_id: int, user: CurrentUser, db: DB, file: str = ""):
    sdk = owned(db, m.SDK, sdk_id, user)
    files = _sdk_files(sdk)
    if file:
        if file not in files:  # exact keys only, so no path traversal
            raise HTTPException(404, "File not found")
        name = file.rsplit("/", 1)[-1]
        return Response(files[file], media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return Response(zip_bytes(files), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{sdk.language}-sdk-{sdk.id}.zip"'})


@router.delete("/sdks/{sdk_id}", tags=["sdk"], status_code=204)
def delete_sdk(sdk_id: int, user: CurrentUser, db: DB):
    import shutil

    sdk = owned(db, m.SDK, sdk_id, user)
    if sdk.path:
        shutil.rmtree(sdk.path, ignore_errors=True)
    db.delete(sdk)
    db.commit()


# ---------------------------------------------------------------- Documentation studio

@router.post("/projects/{project_id}/specs", tags=["docs"], status_code=201)
def create_spec(data: SpecIn, project: OwnedProject, user: CurrentUser, db: DB):
    endpoints = project_endpoints(db, project.id)
    if not endpoints:
        raise HTTPException(400, "No endpoints yet. Capture or import traffic first.")
    title = data.title or f"{project.name} API"
    version = 1 + (db.scalar(select(func.count(m.Spec.id)).where(m.Spec.project_id == project.id)) or 0)
    spec = m.Spec(project_id=project.id, title=title, content=build_openapi(title, endpoints), version=version)
    db.add(spec)
    audit(db, user.id, "docs.generate", project.id, title)
    db.commit()
    return {**spec.as_dict(), "errors": validate_openapi(spec.content)}


@router.get("/projects/{project_id}/specs", tags=["docs"])
def list_specs(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.Spec).where(m.Spec.project_id == project.id).order_by(m.Spec.id.desc()))
    return [r.as_dict("content") for r in rows]


@router.get("/specs/{spec_id}", tags=["docs"])
def get_spec(spec_id: int, user: CurrentUser, db: DB):
    spec = owned(db, m.Spec, spec_id, user)
    return {**spec.as_dict(), "yaml": to_yaml(spec.content), "markdown": to_markdown(spec.content)}


def _parse_document(text: str) -> dict:
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise HTTPException(400, f"Could not parse: {str(exc)[:200]}") from exc
    if not isinstance(document, dict):
        raise HTTPException(400, "The document must be an object")
    return json.loads(json.dumps(document, default=str))


@router.post("/specs/validate", tags=["docs"])
def validate_spec(data: SpecUpdate, user: CurrentUser):
    return {"errors": validate_openapi(_parse_document(data.content))}


@router.put("/specs/{spec_id}", tags=["docs"])
def save_spec(spec_id: int, data: SpecUpdate, user: CurrentUser, db: DB):
    spec = owned(db, m.Spec, spec_id, user)
    document = _parse_document(data.content)
    if errors := validate_openapi(document):
        raise HTTPException(422, f"Not saved. {errors[0]}")
    spec.content = document
    audit(db, user.id, "docs.save", spec.project_id, spec.title)
    db.commit()
    return {"ok": True, "errors": []}


@router.get("/specs/{spec_id}/export", tags=["docs"])
def export_spec(spec_id: int, user: CurrentUser, db: DB, format: str = "yaml"):
    spec = owned(db, m.Spec, spec_id, user)
    if format == "yaml":
        content, name, media = to_yaml(spec.content), "openapi.yaml", "application/yaml"
    elif format == "json":
        content, name, media = json.dumps(spec.content, indent=2), "openapi.json", "application/json"
    elif format == "markdown":
        content, name, media = to_markdown(spec.content), "API.md", "text/markdown"
    elif format == "schemas":
        schemas = {}
        for path, operations in spec.content.get("paths", {}).items():
            for method, op in operations.items():
                for status, response in (op.get("responses") or {}).items():
                    if schema := (response.get("content") or {}).get("application/json", {}).get("schema"):
                        schemas[f"{op.get('operationId', method + path)}_{status}"] = {
                            "$schema": "https://json-schema.org/draft/2020-12/schema", **schema}
        content, name, media = json.dumps(schemas, indent=2), "schemas.json", "application/json"
    else:
        raise HTTPException(400, "Format must be yaml, json, markdown or schemas")
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.delete("/specs/{spec_id}", tags=["docs"], status_code=204)
def delete_spec(spec_id: int, user: CurrentUser, db: DB):
    db.delete(owned(db, m.Spec, spec_id, user))
    db.commit()
