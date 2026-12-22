FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright TRACEFORGE_USE_KEYRING=false
WORKDIR /app
COPY backend/requirements.txt backend/
# Playwright's bundled Node needs libatomic, which the slim image does not ship.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r backend/requirements.txt "psycopg[binary]>=3.2" "redis>=5.2" \
    && playwright install --with-deps chromium
COPY backend/ backend/
COPY scripts/sample_site.py scripts/
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home app && mkdir -p data generated_sdks && chown app data generated_sdks
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
