# TraceForge architecture

*Discover. Understand. Test. Generate. Secure.*

## 1. Shape

```
React + Vite SPA  ──REST /api/*, WebSocket /ws/*──►  FastAPI
                                                      ├─ api/        routers, auth, project authorization
                                                      ├─ services/   orchestration (capture, AI, automation)
                                                      ├─ engines/    pure logic: extract, diff, scan
                                                      ├─ generators/ OpenAPI, Markdown, 9 SDK languages
                                                      ├─ browser/    Playwright sessions, screencast
                                                      ├─ security/   netguard, egress proxy, redaction, sandbox
                                                      ├─ ai/         provider plugins (Claude, Ollama)
                                                      └─ database/   SQLAlchemy 2 + Alembic
                                                            │
                                              SQLite (local) / PostgreSQL (production)
```

One process serves the API and, in production, the built SPA. No queue server is needed:
long jobs are asyncio tasks. Redis is optional and only shares rate limits between
several API processes.

## 2. Trust boundaries

| Boundary | Control |
|---|---|
| User → API | scrypt passwords, signed session token (HttpOnly cookie or bearer), ownership check on every object |
| Server → target | `security/netguard.py`: domain allowlist, public-IP check, metadata ranges always blocked, connection pinned to the validated IP |
| Chromium → network | all browser traffic goes through an in-process egress proxy that applies netguard at connect time, so DNS rebinding and redirects cannot reach internal hosts |
| Capture → storage | redacted at ingestion (raw secrets are never written), bodies encrypted at rest |
| Capture → AI | redacted again, wrapped as untrusted data, local-only mode blocks cloud providers |
| Generated code → machine | runs only in a Docker sandbox, started by hand, network off unless approved |

## 3. Database design

All ids are integers and every table has `created_at`. Children cascade on delete.

| Table | Key columns | Belongs to |
|---|---|---|
| users | email (unique), password_hash | |
| projects | owner_id, name, description | users |
| authorized_domains | project_id, hostname, port, attested; unique(project, hostname, port) | projects |
| browser_sessions | project_id, start_url, objective, status | projects |
| capture_sessions | project_id, browser_session_id, name, source (browser/har/playground) | projects |
| requests | capture_id, method, url, host, path, query, headers, body*, resource_type, initiator, started_at | capture_sessions |
| responses | request_id (unique), status, headers, body*, content_type, size, duration_ms, failure | requests |
| endpoints | project_id, method, host, path_template, category, auth, params, pagination, rate_limit, hits; unique(project, method, host, path) | projects |
| endpoint_schemas | endpoint_id, kind (request/response), status, body (JSON Schema) | endpoints |
| specs | project_id, title, content, version | projects |
| sdks | project_id, language, version, path, operations | projects |
| ai_sessions, ai_messages | project_id, provider, model; role, content, citations | projects |
| ai_usage | project_id, provider, model, input_tokens, output_tokens, purpose | projects |
| findings | project_id, rule, severity, title, detail, evidence, status | projects |
| change_reports | project_id, base_capture_id, head_capture_id, changes, approved | projects |
| saved_requests | project_id, collection, name, definition | projects |
| environment_variables | project_id, name, value*, secret | projects |
| test_executions | project_id, saved_request_id, status, duration_ms, assertions, passed | projects |
| workflows, workflow_runs | project_id, nodes, edges, interval; status, log, cursor | projects |
| audit_events | user_id, project_id, action, detail | |
| settings | owner_id, key, value | users |

`*` encrypted at rest (Fernet). Indexes: every foreign key, `requests(capture_id, id)`,
`requests(host, path)`, `responses(status)`, `audit_events(created_at)`.
Request and response schemas share one table, distinguished by `kind`.

## 4. Module breakdown

| UI module | API prefix | Core code |
|---|---|---|
| Overview | `/api/overview` | aggregate queries |
| API Discovery, Projects | `/api/projects`, `…/endpoints` | `engines/extract.py` |
| Browser Studio | `…/browser`, `/api/browser/{id}`, `/ws/browser/{id}` | `browser/manager.py` |
| Network Inspector | `…/requests`, `…/captures`, `…/har` | `engines/har.py` |
| AI Engineer, Health Assistant | `/api/ai`, `…/ai` | `ai/` |
| SDK Generator | `/api/sdk`, `…/sdks` | `generators/sdk/` |
| Documentation | `…/specs`, `/api/specs` | `generators/openapi.py` |
| API Playground | `…/playground`, `…/variables` | `services/playground.py` |
| Security Center | `…/security`, `/api/findings` | `engines/scan.py`, `security/sandbox.py` |
| Change Intelligence | `…/changes`, `/api/changes` | `engines/diff.py` |
| Automation Studio | `…/automation`, `/api/automation` | `services/automation.py` |
| GitHub manager | `/api/github`, `…/github` | `services/github.py` |
| Settings | `/api/settings` | retention, AI choice, audit |

`…` stands for `/api/projects/{id}`. The full reference is served at `/docs`.

## 5. Development plan

| Phase | Deliverable | Exit check |
|---|---|---|
| 1 Foundation | config, DB, migrations, auth, projects, domains, UI shell | backend starts, migrations run, auth tests |
| 2 Discovery | netguard, proxy, browser studio, capture, HAR, extraction, inspector | capture from the bundled sample site |
| 3 AI engineering | providers, OpenAPI, docs, SDKs | provider tests against mock servers, generated SDK tests run |
| 4 Testing and security | playground, redaction, scanning, sandbox | security tests |
| 5 Advanced | change detection, assistant, automation, project management | diff and workflow tests |
| 6 Release | GitHub, Docker, CI, docs, regression | full test run, screenshots, report |

## 6. Deliberate limits

- No CAPTCHA, MFA or access-control bypass and no stealth. The user signs in by hand in the
  visible browser, and cookies live only in that temporary browser context.
- Generated code never runs directly on the host. Without Docker the sandbox refuses to run
  it, because a plain subprocess cannot restrict filesystem and network access.
- AI-assisted navigation proposes one step at a time and waits for approval.
