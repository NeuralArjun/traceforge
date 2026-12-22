# Installing on Windows 11

## 1. Prerequisites

| Tool | Needed for | Install |
|---|---|---|
| Python 3.12+ | backend | `winget install Python.Python.3.12` |
| Node.js 22+ | frontend | `winget install OpenJS.NodeJS` |
| Docker Desktop (optional) | code sandbox, Compose | `winget install Docker.DockerDesktop` |
| GitHub CLI (optional) | publishing | `winget install GitHub.cli` |
| Ollama (optional) | local models | `winget install Ollama.Ollama` |

## 2. Set up

From the `traceforge` folder in a VS Code terminal:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

It creates `backend\.venv`, installs dependencies and Chromium, copies `.env.example` to `.env`
if missing, and builds the frontend.

## 3. Run

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run.ps1
```

Add `-Sample` to also start the sample shop on port 8765 and allow TraceForge to reach it.
Stop with Ctrl+C. Data is stored in `data\`; back up `data\` together with your encryption key.

## 4. Publishing to GitHub

1. `winget install --id GitHub.cli`, then open a new terminal.
2. `gh auth login` (GitHub.com, HTTPS, web browser). Check with `gh auth status`.
3. Set your identity: `git config --global user.name "..."` and `user.email`.
4. In the app: Projects → GitHub → review the file list → approve. This publishes generated
   SDKs only.

To publish TraceForge itself, review `git ls-files` first, then:

```powershell
gh repo create traceforge --private --source . --remote origin --push --description "An AI-powered API discovery and intelligence studio for inspecting network traffic, reverse engineering authorized APIs, generating typed SDKs, documenting endpoints, testing integrations and monitoring API changes."
```

Change `--private` to `--public` only when you intend everyone to see it.

## Troubleshooting

- **Chromium missing:** `backend\.venv\Scripts\python -m playwright install chromium`
- **A local site is blocked:** add `host:port` to `TRACEFORGE_LOCAL_TARGETS` in `.env`, then restart.
- **Stored values cannot be decrypted:** the master key changed; restore it or delete `data\`.
