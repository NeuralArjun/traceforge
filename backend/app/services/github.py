"""Publish generated output to GitHub with the gh CLI, only after explicit approval."""

import asyncio
import re
import shutil
from pathlib import Path

from app.engines.scan import scan_code
from app.generators.sdk import write_files

REPO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
TAG = re.compile(r"^v?\d+\.\d+\.\d+(-[\w.]+)?$")
SETUP = [
    "Install GitHub CLI: winget install --id GitHub.cli",
    "Open a new terminal, then run: gh auth login",
    "Choose GitHub.com, HTTPS and 'Login with a web browser'.",
    "Check it with: gh auth status",
    "Set your identity: git config --global user.name \"Your Name\" and git config --global user.email you@example.com",
]


class GitHubError(Exception):
    pass


async def _run(*args: str, cwd: Path | None = None, check: bool = True) -> tuple[int, str]:
    try:
        process = await asyncio.create_subprocess_exec(
            *args, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except FileNotFoundError as exc:
        raise GitHubError(f"{args[0]} is not installed. " + " ".join(SETUP[:2])) from exc
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 120)
    except asyncio.TimeoutError as exc:
        process.kill()
        raise GitHubError(f"{args[0]} timed out") from exc
    text = output.decode("utf-8", "replace").strip()
    if check and process.returncode:
        raise GitHubError(f"{' '.join(args[:2])} failed: {text[-400:]}")
    return process.returncode or 0, text


async def status() -> dict:
    git, gh = bool(shutil.which("git")), bool(shutil.which("gh"))
    account, authenticated = "", False
    if gh:
        code, output = await _run("gh", "auth", "status", check=False)
        authenticated = code == 0
        match = re.search(r"account (\S+)|Logged in to \S+ as (\S+)", output)
        account = (match.group(1) or match.group(2)) if match else ""
    return {"git": git, "gh": gh, "authenticated": authenticated, "account": account, "setup": [] if authenticated else SETUP}


def check_publishable(files: dict[str, str]) -> list[dict]:
    """Block secrets and raw captures from ever being committed."""
    problems = [f for f in scan_code(files) if f["rule"] in ("secret-literal", "hardcoded-secret")
                and "/tests/" not in f"/{f['evidence']}" and not f["evidence"].split(":")[0].endswith(("_test.go", ".test.js", ".test.ts"))]
    problems += [{"rule": "forbidden-file", "title": f"{name} must not be published", "evidence": name}
                 for name in files if name.endswith((".har", ".db", ".key")) or re.search(r"(^|/)\.env(?!\.example)", name)]
    return problems


async def publish(directory: Path, files: dict[str, str], repo: str, visibility: str, description: str,
                  message: str, create: bool, tag: str = "") -> dict:
    if not REPO_NAME.match(repo):
        raise GitHubError("Repository names may contain letters, digits, dot, dash and underscore")
    if visibility not in ("private", "public"):
        raise GitHubError("Visibility must be private or public")
    if tag and not TAG.match(tag):
        raise GitHubError("Tags look like v1.2.3")
    if problems := check_publishable(files):
        raise GitHubError("Refusing to publish: " + "; ".join(p["title"] for p in problems[:5]))
    state = await status()
    if not state["authenticated"]:
        raise GitHubError("GitHub CLI is not signed in. " + " ".join(state["setup"]))

    write_files(directory, files)
    if not (directory / ".git").exists():
        await _run("git", "init", "-b", "main", cwd=directory)
    await _run("git", "add", "-A", cwd=directory)
    code, _ = await _run("git", "diff", "--cached", "--quiet", cwd=directory, check=False)
    if code:
        await _run("git", "commit", "-m", message[:200] or "Update generated API client", cwd=directory)
    if tag:
        await _run("git", "tag", "-f", tag, cwd=directory)
    has_remote = (await _run("git", "remote", "get-url", "origin", cwd=directory, check=False))[0] == 0
    if not has_remote:
        if not create:
            raise GitHubError("No remote yet. Approve repository creation first.")
        await _run("gh", "repo", "create", repo, f"--{visibility}", "--source", ".", "--remote", "origin",
                   "--description", description[:300], cwd=directory)
    await _run("git", "push", "-u", "origin", "main", cwd=directory)
    if tag:
        await _run("git", "push", "origin", tag, cwd=directory)
        await _run("gh", "release", "create", tag, "--title", tag, "--generate-notes", cwd=directory)
    _, url = await _run("gh", "repo", "view", "--json", "url", "-q", ".url", cwd=directory, check=False)
    return {"url": url, "files": sorted(files), "tag": tag}
