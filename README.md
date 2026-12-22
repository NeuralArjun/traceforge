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
  <a href="#-how-to-use-it-step-by-step">How to use</a> ·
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
<summary><b>Run with Docker (image build verified; Compose not yet run)</b></summary>

```
docker compose up --build
```

Published on 127.0.0.1:8000 only. The code sandbox is unavailable inside the container, because
the host Docker socket is deliberately not mounted.

</details>

## 📖 How to use it, step by step

The steps below use the bundled sample shop, so you can try everything without touching a real
site. Complete the [quick start](#-quick-start) first. For your own site, use its host name and
only proceed if you have permission.

### 1. Create your account and a project
Open http://127.0.0.1:8000, choose **First time here? Create an account**, and use a password of
at least 10 characters. Then go to **Projects**, enter a **New project name** and select
**Create project**.

### 2. Authorize the target
On the same page, under **Authorized domains**, enter host `127.0.0.1` and port `8765`, tick
**I own this site or have permission to analyze it**, and select **Authorize domain**. Leave the
port empty for a normal public website. Nothing outside this list is ever requested.

### 3. Discover
Open **API Discovery**, enter the **Start URL** `http://127.0.0.1:8765/` and, if you like, what
you want to learn. **Check compatibility** tests the address. **Open browser and capture** starts
recording.

### 4. Browse
In **Browser Studio**, click inside the live view to use the site: press its buttons, search,
page through lists. Each request appears on the right. For help, pick an AI provider, select
**Suggest step**, then **Approve and run**. Select **End session** when you are done.

> Signing in to a site? Do it yourself in the live view. TraceForge does not bypass logins,
> CAPTCHA or MFA.

### 5. Inspect the traffic
**Network Inspector** lists every request with secrets removed. Filter by method, status or type,
open a row for headers, body and preview, and export a HAR file. You can also import a HAR file
from **API Discovery**.

### 6. Explore the API
**API Explorer** groups requests into endpoints with their parameters, schemas, authentication
and pagination. **Open in Playground** turns one into a ready-to-send request.

### 7. Ask the AI engineer
In **AI Engineer**, ask questions such as *Which endpoints require authentication?* or *Why would
a request get a 403?* Answers link to the requests and endpoints they rely on.

### 8. Generate an SDK
In **SDK Generator**, choose a language and select **Generate**. Read the files, then download one
file or the **ZIP**. **Run tests** needs Docker and asks for your approval.

### 9. Write the documentation
In **Documentation**, select **Generate from inventory**. Use the **Viewer**, **Edit** and
**Markdown** tabs, **Validate** your changes, **Save**, and export as YAML, JSON, Markdown or
JSON Schemas.

### 10. Test requests
In **API Playground**, set the method and URL, add query, headers, body, authentication and
assertions, then **Send**. Store tokens as secret **Environment variables** and use them as
`{{token}}`. PUT, PATCH and DELETE ask for confirmation. The **Code** tab exports cURL, Python,
JavaScript or TypeScript.

### 11. Check security
In **Security Center**, select **Scan traffic and SDKs**. Paste source files or a
`requirements.txt` / `package.json` to scan code and dependencies.

### 12. Detect changes
Capture the same site again after it changes, open **Change Intelligence**, pick **Before** and
**After**, and select **Compare**. Review the breaking changes, then approve SDK regeneration.
To try it, restart the sample shop with `--v2`:

```powershell
backend\.venv\Scripts\python scripts\sample_site.py --port 8765 --v2
```

(Run `scripts\run.ps1` without `-Sample` for this, with `TRACEFORGE_LOCAL_TARGETS=127.0.0.1:8765`
in `.env`.)

### 13. Automate
In **Automation Studio**, add nodes such as **+ HTTP request**, **+ Manual approval** and
**+ Generate SDK**, then **Save** and **Run**. A schedule runs only if you set an interval.

### 14. Export and publish
**Projects → Export** downloads a project. The **GitHub** panel publishes generated SDKs after
you review the file list; it needs the [GitHub CLI](documentation/INSTALL_WINDOWS.md#4-publishing-to-github).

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

| Verified | Not yet verified |
|---|---|
| Backend, frontend and end-to-end tests on Windows and Ubuntu (CI) | Running the container, and Docker Compose |
| SDK tests for all 9 languages (PowerShell on Windows, the rest also on Ubuntu) | The code sandbox |
| Docker image builds (CI) | PostgreSQL, Redis, real Claude and Ollama |
| Windows setup and run scripts, 81% backend line coverage | In-app GitHub publishing, independent security review |

Details are in the [testing report](documentation/REPORT.md).

## 🤝 Contributing

Issues and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and
[DEVELOPMENT.md](documentation/DEVELOPMENT.md). See the [changelog](CHANGELOG.md).

## 📄 License

[MIT](LICENSE). Inspired by the idea behind
[reverse-api-engineer](https://github.com/kalil0321/reverse-api-engineer); TraceForge is an
independent implementation and shares no code or branding with it.
