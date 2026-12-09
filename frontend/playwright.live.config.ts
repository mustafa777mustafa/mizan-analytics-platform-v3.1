import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const cachedHeadlessShell =
  "/home/mustafa/.cache/ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-linux64/chrome-headless-shell";

const executablePath =
  process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ||
  (fs.existsSync(cachedHeadlessShell) ? cachedHeadlessShell : undefined);

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "..");
const backendDir = path.join(repoRoot, "backend");
const uvicornCommand =
  ".venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18000";

export default defineConfig({
  testDir: "./e2e-live",
  timeout: 45_000,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4174",
    trace: "on-first-retry",
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  webServer: [
    {
      command: uvicornCommand,
      cwd: backendDir,
      url: "http://127.0.0.1:18000/api/v1/ready",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        APP_ENV: "test",
        COOKIE_SECURE: "false",
        CORS_ORIGINS: "http://127.0.0.1:4174,http://localhost:4174",
      },
    },
    {
      command: "npx vite --host 127.0.0.1 --port 4174",
      cwd: currentDir,
      url: "http://127.0.0.1:4174",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        VITE_API_BASE_URL: "http://127.0.0.1:18000",
      },
    },
  ],
  projects: [
    {
      name: "chromium-desktop-live",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
  ],
});
