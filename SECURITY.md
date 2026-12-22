# Security policy

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting on this repository. Do not open a public
issue with exploit details, and never attach real credentials or captures.

## Protections

- Domain authorization per project; private, loopback, link-local and metadata addresses are
  blocked. Connections are pinned to the validated IP, and all browser traffic passes through an
  egress proxy that applies the same checks, to prevent DNS rebinding.
- Credentials are redacted before storage and again before any AI call. Bodies, secret variables
  and conversations are encrypted at rest. Deleted SQLite rows are overwritten.
- Page text and API responses are treated as untrusted data. AI browser actions need approval.
- Generated code runs only in a Docker sandbox, started by hand, with network off by default.
- Destructive HTTP methods need explicit confirmation. Actions are written to an audit log.
- Publishing to GitHub requires approval and refuses captures, databases, keys and `.env` files.

## Limits you should know

- Redaction is pattern based. Review exports before sharing them: unusual secret formats or
  personal data in response bodies can survive.
- TraceForge is designed for one user or a trusted team on a private machine. Only sign-in is
  rate limited (in memory). Do not expose it to the internet without a reverse proxy, TLS,
  `TRACEFORGE_COOKIE_SECURE=true` and `TRACEFORGE_ALLOW_REGISTRATION=false`.
- Anyone with an account can add `TRACEFORGE_LOCAL_TARGETS` hosts to their own projects.
