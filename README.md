<p align="center">
  <img src="documentation/banner.svg" alt="TraceForge: API Discovery and Intelligence Studio" width="100%">
</p>

<p align="center">
  <a href="https://github.com/NeuralArjun/traceforge/actions/workflows/ci.yml"><img src="https://github.com/NeuralArjun/traceforge/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <img src="https://img.shields.io/badge/license-MIT-f5a524" alt="MIT license">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776ab?logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React_19-20232a?logo=react&logoColor=61dafb" alt="React 19">
  <img src="https://img.shields.io/badge/TypeScript-3178c6?logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/Playwright-2ead33?logo=playwright&logoColor=white" alt="Playwright">
</p>

<p align="center">
  <b>Browse a site you are authorized to analyze. Get its API inventory, typed SDKs, docs, tests and a security report.</b>
</p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-what-you-get">Features</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-safety-by-design">Safety</a> ·
  <a href="#-project-status">Status</a>
</p>

![Overview dashboard](documentation/screenshots/overview.png)

> [!IMPORTANT]
> Use TraceForge only on websites and APIs you own or have permission to analyze. It does not
> bypass CAPTCHA, MFA, authentication or access controls, and it has no stealth mode.

## ✨ What you get

| | Feature | Highlights |
|---|---|---|
| 🧭 | **Discovery & Browser Studio** | Isolated Chromium with live view, domain allowlist, AI step suggestions you approve, screenshots, HAR |
| 🔬 | **Network Inspector** | Search, filter, sort, group, timeline, JSON view, duplicate detection, HAR import and export |
| 🗺️ | **API Explorer** | Deduplicated endpoints with inferred schemas, authentication, pagination and rate limits |
| 🤖 | **AI API Engineer** | Answers that cite requests and endpoints. Claude, Ollama, or built-in analysis with no model |
| 📦 | **SDK Factory** | Python · JavaScript · TypeScript · Go · Java · C# · PHP · Ruby · PowerShell |
| 📚 | **Documentation Studio** | OpenAPI 3, Markdown and JSON Schemas: view, edit, validate, export |
| 🚀 | **API Playground** | Variables, collections, assertions, code export, approval for destructive methods |
| 🛡️ | **Security Center** | Redaction, traffic and code scanning, dependency scan, Docker sandbox |
| 🔁 | **Change Intelligence** | Compare captures, classify breaking changes, regenerate SDKs after approval |
| ⚙️ | **Automation Studio** | Visual workflows with approval steps, retries and optional scheduling |

## 🚀 Quick start

You need **Python 3.12+** and **Node 22+**. Windows is the primary platform
([full guide](documentation/INSTALL_WINDOWS.md)).

```powershell
git clone https://github.com/NeuralArjun/traceforge.git
cd traceforge
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Sample
```

Then open **http://127.0.0.1:8000** and:

1. Create a local account and a project.
2. Authorize `127.0.0.1`, port `8765` (the bundled sample shop).
3. Start a discovery at `http://127.0.0.1:8765/`.

The API reference is at http://127.0.0.1:8000/docs.

<details>
<summary><b>Connect an AI model (optional)</b></summary>

The built-in analysis needs no model. For Claude, on the machine running the server:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

If Claude Code says its own `/login` is expiring or has ended, run `/login` before going on, or
it can switch to this sign-in without asking, which sends the conversation to your Console
organization and bills it. The default model, `claude-opus-5-6`, needs 30-day data retention.

For local models run `ollama serve`. Set `TRACEFORGE_LOCAL_ONLY=true` to block cloud providers.

</details>

<details>
<summary><b>Run with Docker (not yet verified)</b></summary>

```
docker compose up --build
```

Published on 127.0.0.1:8000 only. The code sandbox is unavailable inside the container, because
the host Docker socket is deliberately not mounted.

</details>

## 📸 Screenshots

| Browser Studio | Network Inspector |
|:---:|:---:|
| ![Browser Studio](documentation/screenshots/browser-studio.png) | ![Network Inspector](documentation/screenshots/network-inspector.png) |
| **API Explorer** | **AI API Engineer** |
| ![API Explorer](documentation/screenshots/api-explorer.png) | ![AI Engineer](documentation/screenshots/ai-engineer.png) |
| **SDK Factory** | **Documentation Studio** |
| ![SDK Factory](documentation/screenshots/sdk-generator.png) | ![Documentation](documentation/screenshots/documentation.png) |
| **API Playground** | **Security Center** |
| ![Playground](documentation/screenshots/playground.png) | ![Security Center](documentation/screenshots/security-center.png) |
| **Automation Studio** | **Light theme** |
| ![Automation Studio](documentation/screenshots/automation-studio.png) | ![Light theme](documentation/screenshots/overview-light.png) |

## 🧩 How it works

```mermaid
flowchart LR
    A[Authorized site] <--> P[Egress proxy<br/>allowlist + IP checks]
    P <--> B[Isolated Chromium]
    B --> R[Redaction]
    R --> D[(Encrypted store)]
    D --> E[Endpoint and schema<br/>extraction]
    E --> S[SDKs]
    E --> O[OpenAPI and docs]
    E --> C[Change reports]
    D --> AI[AI Engineer<br/>redacted context only]
```

**Stack:** FastAPI, SQLAlchemy, Alembic, HTTPX and Playwright behind a React, TypeScript, Vite
and Tailwind interface. SQLite locally, with PostgreSQL and Redis as options. More in
[ARCHITECTURE.md](documentation/ARCHITECTURE.md).

## 🔒 Safety by design

- **Allowlist first:** nothing is requested outside domains you authorize.
- **SSRF and DNS-rebinding protection:** internal networks and cloud metadata are blocked.
- **Secrets are redacted** before storage and before any AI call.
- **You approve** AI browser actions, destructive requests and publishing.
- **Generated code runs only in a sandbox**, never automatically, with network off by default.

Read the [security policy](SECURITY.md), including its limits.

## ✅ Project status

Version 1.0.0, first release. What has and has not been checked:

| Verified locally | Not yet verified |
|---|---|
| 46 backend tests, 81% line coverage | Go, PHP and Ruby SDK tests |
| 4 frontend tests and 1 end-to-end browser journey | Docker image, Compose and the code sandbox |
| Python, JS, TS, Java, C#, PowerShell SDK tests | PostgreSQL, Redis, real Claude and Ollama |
| Windows setup and run scripts | In-app GitHub publishing, independent security review |

Details are in the [testing report](documentation/REPORT.md).

## 🤝 Contributing

Issues and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and
[DEVELOPMENT.md](documentation/DEVELOPMENT.md). See the [changelog](CHANGELOG.md).

## 📄 License

[MIT](LICENSE). Inspired by the idea behind
[reverse-api-engineer](https://github.com/kalil0321/reverse-api-engineer); TraceForge is an
independent implementation and shares no code or branding with it.
