# TraceForge

**Discover. Understand. Test. Generate. Secure.**

An AI-powered API discovery and intelligence studio. Point it at a site you are authorized to
analyze, browse in the built-in browser, and get an API inventory, typed SDKs, OpenAPI
documentation, tests, security findings and change reports.

![Overview](documentation/screenshots/overview.png)

> Use TraceForge only on websites and APIs you own or have permission to analyze. It does not
> bypass CAPTCHA, MFA, authentication or access controls, and it has no stealth mode.

## Features

| Area | What you get |
|---|---|
| Discovery and Browser Studio | Isolated Chromium with live view, domain allowlist, AI step suggestions you approve, screenshots, HAR |
| Network Inspector | Search, filter, sort, group, timeline, JSON view, duplicates, HAR import and export |
| API Explorer | Deduplicated endpoints with inferred schemas, auth, pagination and rate limits |
| AI Engineer | Explanations and answers that cite requests and endpoints; Claude, Ollama, or built-in analysis with no model |
| SDK Factory | Python, JavaScript, TypeScript, Go, Java, C#, PHP, Ruby, PowerShell |
| Documentation Studio | OpenAPI 3, Markdown, JSON Schemas; view, edit, validate, export |
| API Playground | Variables, collections, assertions, code export, approval for destructive methods |
| Security Center | Redaction, traffic and code scanning, dependency scan (OSV), Docker sandbox |
| Change Intelligence | Compare two captures, classify breaking changes, regenerate SDKs after approval |
| Automation Studio | Visual workflows with approval steps, retries, optional schedule |

| Browser Studio | Network Inspector |
|---|---|
| ![Browser Studio](documentation/screenshots/browser-studio.png) | ![Inspector](documentation/screenshots/network-inspector.png) |
| ![Explorer](documentation/screenshots/api-explorer.png) | ![SDK](documentation/screenshots/sdk-generator.png) |

## Quick start (Windows)

Needs Python 3.12+ and Node 22+. Full guide: [documentation/INSTALL_WINDOWS.md](documentation/INSTALL_WINDOWS.md).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run.ps1 -Sample
```

Open http://127.0.0.1:8000, create a local account and a project, authorize `127.0.0.1` port
`8765` (the bundled sample shop), then start a discovery at `http://127.0.0.1:8765/`.
API reference: http://127.0.0.1:8000/docs.

## AI providers

The built-in analysis needs no model. For Claude, on the machine running the server:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

If Claude Code says its own `/login` is expiring or has ended, run `/login` before going on, or
it can switch to this sign-in without asking, which sends the conversation to your Console
organization and bills it. The default model, `claude-opus-5-6`, needs 30-day data retention.

For local models run `ollama serve`. Set `TRACEFORGE_LOCAL_ONLY=true` to block cloud providers.

## Docker

```
docker compose up --build
```

The service is published on 127.0.0.1:8000 only. The code sandbox is unavailable inside the
container (it would need the host Docker socket, which is deliberately not mounted).

## Documentation

- [Architecture](documentation/ARCHITECTURE.md)
- [Features and development](documentation/DEVELOPMENT.md)
- [Feature and testing report](documentation/REPORT.md), including what is **not** verified
- [Security policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

Inspired by the idea behind
[reverse-api-engineer](https://github.com/kalil0321/reverse-api-engineer). TraceForge is an
independent implementation and shares no code or branding with it.

MIT licensed.
