import { existsSync, rmSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

// Runs the built app and the sample shop. Build the frontend first: npm run build
const root = fileURLToPath(new URL("..", import.meta.url));
const venv = `${root}backend/.venv/${process.platform === "win32" ? "Scripts/python.exe" : "bin/python"}`;
const python = process.env.PYTHON ?? (existsSync(venv) ? `"${venv}"` : "python");
const data = fileURLToPath(new URL(".e2e-data", import.meta.url));
if (!process.env.TEST_WORKER_INDEX) rmSync(data, { recursive: true, force: true });

export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:8017", viewport: { width: 1440, height: 900 } },
  webServer: [
    { command: `${python} "${root}scripts/sample_site.py" --port 8765`, url: "http://127.0.0.1:8765/", reuseExistingServer: false },
    {
      command: `${python} -m uvicorn app.main:app --app-dir "${root}backend" --port 8017`,
      url: "http://127.0.0.1:8017/api/health",
      reuseExistingServer: false,
      env: {
        TRACEFORGE_DATA_DIR: data,
        TRACEFORGE_GENERATED_DIR: `${data}/generated`,
        TRACEFORGE_DATABASE_URL: "",
        TRACEFORGE_USE_KEYRING: "false",
        TRACEFORGE_LOCAL_TARGETS: "127.0.0.1:8765",
      },
    },
  ],
});
