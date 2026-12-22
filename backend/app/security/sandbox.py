"""Run generated SDK tests in a locked-down Docker container. There is no host fallback:
a plain subprocess cannot restrict filesystem or network access, so we refuse instead."""

import asyncio
import shutil
import uuid
from pathlib import Path

from app.core.config import get_settings

RUNNERS = {
    "python": ("python:3.12-alpine", "python -m unittest discover -s tests"),
    "javascript": ("node:22-alpine", "node --test tests/client.test.js"),
    "typescript": ("node:22-alpine", "node --experimental-strip-types --test tests/client.test.ts"),
    "go": ("golang:1.23-alpine", "GOCACHE=/tmp/gocache go test ./..."),
    "java": ("eclipse-temurin:17-jdk-alpine", 'javac -d out $(find src -name "*.java") && java -cp out $(cd out && find . -name ClientTest.class | sed "s|^./||;s|.class$||;s|/|.|g")'),
    "csharp": ("mcr.microsoft.com/dotnet/sdk:8.0", "DOTNET_CLI_HOME=/tmp DOTNET_NOLOGO=1 dotnet run --project tests"),
    "php": ("php:8.3-cli-alpine", "php tests/ClientTest.php"),
    "ruby": ("ruby:3.3-alpine", "ruby test/test_client.rb"),
    "powershell": ("mcr.microsoft.com/powershell:latest", "pwsh -NoProfile -File tests/Client.Tests.ps1"),
}


async def _run(args: list[str], timeout: float) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return 124, f"Timed out after {int(timeout)} seconds"
    return process.returncode or 0, output.decode("utf-8", "replace")[-20000:]


async def status() -> dict:
    if not shutil.which("docker"):
        return {"available": False, "reason": "Docker is not installed."}
    code, _ = await _run(["docker", "info", "--format", "{{.ServerVersion}}"], 15)
    return {"available": code == 0, "reason": "" if code == 0 else "Docker is installed but its engine is not running."}


def command(directory: Path, language: str, allow_network: bool, name: str) -> list[str]:
    image, test = RUNNERS[language]
    return [
        "docker", "run", "--rm", "--name", name,
        "--network", "bridge" if allow_network else "none",
        "--read-only", "--tmpfs", "/tmp:exec,size=512m",
        "--memory", "768m", "--cpus", "1", "--pids-limit", "256",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "-e", "HOME=/tmp",
        "-v", f"{directory.resolve()}:/src:ro",
        image, "sh", "-c", f"cp -r /src /tmp/work && cd /tmp/work && {test}",
    ]


async def run_tests(directory: Path, language: str, allow_network: bool = False) -> dict:
    if language not in RUNNERS:
        raise ValueError(f"No sandbox runner for {language}")
    state = await status()
    if not state["available"]:
        return {"ran": False, "passed": False, "output": state["reason"] + " Generated code is never run directly on your machine."}
    image = RUNNERS[language][0]
    code, _ = await _run(["docker", "image", "inspect", image], 30)
    if code != 0:
        code, output = await _run(["docker", "pull", image], 600)
        if code != 0:
            return {"ran": False, "passed": False, "output": output}
    name = f"traceforge-{uuid.uuid4().hex[:12]}"
    code, output = await _run(command(directory, language, allow_network, name), get_settings().sandbox_timeout)
    if code == 124:
        await _run(["docker", "rm", "-f", name], 30)
    return {"ran": True, "passed": code == 0, "exit_code": code, "network": allow_network, "output": output}
