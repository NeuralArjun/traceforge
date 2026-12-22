# Features and development

## Using the features

1. **Projects:** create one and authorize domains (you attest you have permission).
2. **API Discovery:** check compatibility, then open the browser. Writes other than POST are off
   unless you allow them. You can also import a HAR file.
3. **Browser Studio:** click the live view, type, navigate. Ask for an AI step and approve it.
4. **Inspector and Explorer:** examine traffic, then the deduplicated inventory.
5. **SDK, Documentation, Playground:** generate, edit, export, test.
6. **Security, Changes, Automation:** scan; compare two captures; chain tasks with approvals.

## Development

Backend with reload, and the Vite dev server (proxies `/api` and `/ws` to port 8000):

```powershell
backend\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload
```

```powershell
npm --prefix frontend run dev
```

## Tests

```powershell
backend\.venv\Scripts\python -m pytest backend\tests
```

```powershell
npm --prefix frontend test
```

```powershell
npm --prefix frontend run build
```

```powershell
npm --prefix frontend run e2e
```

The end-to-end test needs a fresh build and ports 8017 and 8765 free. It rewrites
`documentation/screenshots`. Generated SDK tests are skipped for toolchains you do not have.

## Changing the database

Edit `backend/app/models/models.py`, then from `backend/`:

```powershell
.venv\Scripts\python -m alembic revision --autogenerate -m "describe change"
```

Migrations run at start-up. For PostgreSQL install `psycopg[binary]` and set
`TRACEFORGE_DATABASE_URL=postgresql+psycopg://user:password@host/db`.
