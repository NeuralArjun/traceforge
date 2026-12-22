"""SDK factory: one intermediate model, nine emitters."""

import copy
import io
import zipfile
from pathlib import Path

from app.generators.sdk.compiled import csharp_sdk, go_sdk, java_sdk
from app.generators.sdk.model import build_ir
from app.generators.sdk.py_js import js_sdk, python_sdk
from app.generators.sdk.scripting import php_sdk, powershell_sdk, ruby_sdk

LANGUAGES = {
    "python": python_sdk,
    "javascript": lambda ir: js_sdk(ir, typed=False),
    "typescript": lambda ir: js_sdk(ir, typed=True),
    "go": go_sdk,
    "java": java_sdk,
    "csharp": csharp_sdk,
    "php": php_sdk,
    "ruby": ruby_sdk,
    "powershell": powershell_sdk,
}


def generate(project_name: str, endpoints: list[dict], language: str, host: str | None = None) -> tuple[dict[str, str], dict]:
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language: {language}")
    ir = build_ir(project_name, endpoints, host)
    return LANGUAGES[language](copy.deepcopy(ir)), ir


def write_files(directory: Path, files: dict[str, str]) -> None:
    root = directory.resolve()
    for name, content in files.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Unsafe file path")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def zip_bytes(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()
