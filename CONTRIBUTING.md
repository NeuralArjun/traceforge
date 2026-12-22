# Contributing

1. Set up with `scripts/setup.ps1` (see [documentation/DEVELOPMENT.md](documentation/DEVELOPMENT.md)).
2. Write a failing test first, then the change.
3. Run the backend tests, frontend tests, build and end-to-end test.
4. Use conventional commits: `feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`, `ci:`.
5. Open a pull request using the template.

Rules that are not negotiable:

- No features that bypass CAPTCHA, MFA, authentication or access controls, or hide capture.
- Never commit real captures, HAR files, tokens or `.env`.
- Every outbound request goes through `backend/app/security/netguard.py`.
- Tests run against the bundled sample site or mock servers only, never third-party sites.
