# Feature completion and testing report (2026-12-23)

## Test results (Windows 11)

| Check | Result |
|---|---|
| Backend tests (`pytest`) | 46 passed, 3 skipped |
| Backend line coverage | 81% (measured before a one-line change to tag pushing) |
| Frontend unit tests (Vitest) | 4 passed. These cover little of the UI; no frontend coverage figure |
| Type check and production build | pass |
| End-to-end (Playwright, real backend and sample shop) | 1 journey passed: all 14 pages, both themes, phone-width overflow check on 5 pages, no console errors apart from the expected 401 before sign-in |
| `scripts/setup.ps1`, `scripts/run.ps1 -Sample` | ran; app, API docs and sample shop answered |
| Generated SDK tests | Python, JavaScript, TypeScript, Java, C#, PowerShell passed |

## GitHub Actions (first runs, 2026-12-23)

- Ubuntu and Windows jobs passed: backend tests, frontend tests, build and end-to-end.
- Ubuntu backend tests: 48 passed, 1 skipped (PowerShell). Go, PHP and Ruby SDK tests ran there.
- The Docker build first failed (`libatomic1` missing from the slim image) and passes after the fix.

## Not verified

- **Sandbox:** its refusal logic exists, but no container has been run. Runtime images were not downloaded.
- **Running the container and Compose:** the image builds in CI but has not been started.
- **PostgreSQL and Redis:** code paths exist, never run.
- **Real Claude and Ollama:** tested only against a local mock server.
- **OSV dependency scan:** tested only against a mock server.
- **GitHub publishing:** `gh` is not installed; only the approval and missing-sign-in errors are tested.
- **Release workflow:** never run.
- **Review:** no independent code review or security review, and no accessibility audit.
- Tests were mostly written after the code, not test-first.
- `backend/app/generators/sdk/compiled.py` is 878 lines, over the 800-line target; splitting it is still to do.

## Feature status

| Module | Status | Gaps |
|---|---|---|
| Discovery, Browser Studio | working | live view is a screencast of a headless browser by default |
| Network Inspector, API Explorer | working | capture names use UTC, other times are local |
| AI Engineer and assistant | working with built-in analysis | real providers unverified |
| SDK Factory | 9 languages generated and tested | tested against the sample shop's API only |
| Documentation Studio | working | |
| API Playground | working | |
| Security Center | working | redaction and scanning are pattern based; export warning is a note, not a prompt |
| Change Intelligence | working | compares two captures at a time, not more |
| Automation Studio | working | scheduler runs only while the server runs |
| GitHub manager | implemented | unverified; release notes are GitHub-generated, no changelog file is written |
| Accounts and data | working | only sign-in is rate limited |

## Screenshots

See [screenshots](screenshots/). They come from the end-to-end test against the sample shop.
"No differences" in the change view is expected: both captures are of the unchanged shop. A test
against the changed version (`--v2`) is in `backend/tests/test_flow.py`.
