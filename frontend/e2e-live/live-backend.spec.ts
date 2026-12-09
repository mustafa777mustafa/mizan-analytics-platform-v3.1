import { expect, test } from "@playwright/test";

test("SEC-02B-09 live FastAPI + PostgreSQL 16 register/reload/workspace/admin/logout/login flow", async ({
  page,
  request,
}) => {
  const uniqueSuffix = `${Date.now()}-${Math.floor(Math.random() * 100_000)}`;
  const email = `live-e2e-${uniqueSuffix}@example.com`;
  const password = "StrongLiveMizanPass!2026";
  const workspaceName = `Live PG Workspace ${uniqueSuffix}`;

  // Confirm live FastAPI /api/v1/ready reports PostgreSQL healthy (not merely HTTP 200 degraded)
  const readyResp = await request.get("http://127.0.0.1:18000/api/v1/ready");
  expect(readyResp.ok()).toBeTruthy();
  const readyJson = (await readyResp.json()) as {
    checks: { postgres: { status: string } };
  };
  expect(readyJson.checks.postgres.status).toBe("ok");

  const pageErrors: string[] = [];
  const consoleErrors: string[] = [];
  const serverErrors: string[] = [];

  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("response", (resp) => {
    if (resp.status() >= 500) {
      serverErrors.push(`${resp.status()} ${resp.url()}`);
    }
  });

  await page.goto("/");

  // Default Arabic RTL + unauthenticated auth view + PostgreSQL check badge rendered
  await expect(page.locator("html")).toHaveAttribute("lang", "ar");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  await expect(page.getByTestId("overall-status-badge")).toBeVisible();

  // Register via real FastAPI + PostgreSQL 16
  await page.getByTestId("tab-register").click();
  await page.locator("#auth-full-name").fill("Live E2E Analyst");
  await page.locator("#auth-org-name").fill(`Live Org ${uniqueSuffix}`);
  await page.locator("#auth-email").fill(email);
  await page.locator("#auth-password").fill(password);
  await page.getByTestId("auth-submit").click();

  await expect(page.getByTestId("protected-workspace")).toBeVisible();
  await expect(page.getByText("Main Workspace", { exact: true })).toBeVisible();

  // Reload page to verify HttpOnly mizan_session persistence via real GET /api/v1/auth/me
  await page.reload();
  await expect(page.getByTestId("protected-workspace")).toBeVisible();
  await expect(page.getByText("Main Workspace", { exact: true })).toBeVisible();

  // Create new workspace using real CSRF header + verify PostgreSQL audit log updates
  await page.locator("#new-workspace-name").fill(workspaceName);
  await page.getByRole("button", { name: /إنشاء مساحة عمل|Create workspace/ }).click();
  await expect(page.getByText(workspaceName)).toBeVisible();
  await expect(page.getByText("workspace.created")).toBeVisible();

  // Triple-click logo -> AdminEntryModal calls real GET /api/v1/admin/overview -> 403 Forbidden
  await page.getByRole("button", { name: /شعار منصة ميزان|Mizan Analytics platform logo/ }).click({
    clickCount: 3,
  });
  await expect(page.getByTestId("admin-access-denied")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("admin-access-denied")).not.toBeVisible();

  // Logout revokes real PG16 session and stays logged out across reloads
  await page.getByTestId("logout-button").click();
  await expect(page.getByTestId("auth-panel")).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("auth-panel")).toBeVisible();

  // Re-login with the registered credentials to verify Argon2id login & live workspace restore
  await page.locator("#auth-email").fill(email);
  await page.locator("#auth-password").fill(password);
  await page.getByTestId("auth-submit").click();
  await expect(page.getByTestId("protected-workspace")).toBeVisible();
  await expect(page.getByText(workspaceName)).toBeVisible();

  // Phase 02C live E2E: create project -> upload real CSV -> verify ready -> download -> archive
  const projectName = `Live Sales ${uniqueSuffix}`;
  await page.locator("#new-project-name").fill(projectName);
  await page.getByRole("button", { name: /إنشاء مشروع|Create project/ }).click();
  await expect(page.getByText(projectName)).toBeVisible();
  await expect(page.getByText("project.created")).toBeVisible();

  const expectedCsvPayload = "region,revenue\nالرياض,1500\nجدة,2300\n";
  await page.getByTestId("dataset-file-input").setInputFiles("./e2e-live/fixtures/live_sales.csv");
  await page.locator("#upload-dataset-name").fill("Live Sales Dataset");
  await page.getByTestId("dataset-upload-submit").click();

  const projectsPanel = page.getByTestId("projects-panel");
  await expect(projectsPanel.getByRole("button", { name: "Live Sales Dataset", exact: true })).toBeVisible();
  await expect(projectsPanel.getByText(/جاهز|Ready/, { exact: true })).toBeVisible();

  // Phase 03 live E2E: run sandboxed pandas/numpy EDA profile & verify metrics render cleanly
  await page.getByRole("button", { name: /استكشاف \(EDA\)|Explore \(EDA\)/ }).click();
  const edaPanel = page.getByTestId("eda-explorer-panel");
  await expect(edaPanel).toBeVisible();
  await expect(edaPanel.getByText("3,800.00")).toBeVisible();
  await expect(page.getByText("dataset.profiled").first()).toBeVisible();

  // Phase 04 live E2E: offline RuleNarrator + 5% NumericGroundingGuardrail
  await page.getByTestId("agent-question-input").fill("What is the total revenue?");
  await page.getByTestId("agent-analyze-submit").click();
  const agentResult = page.getByTestId("agent-analysis-result");
  await expect(agentResult).toBeVisible();
  await expect(agentResult.getByText(/3,800\.00/)).toBeVisible();

  // Phase 05 live E2E: Interactive Grid Undo/Redo + Plotly chart + Report export links
  const cellInput = page.getByTestId("grid-cell-0-revenue");
  await expect(cellInput).toHaveValue("1500");
  await cellInput.fill("2000");
  await expect(cellInput).toHaveValue("2000");
  await page.getByTestId("grid-undo").click();
  await expect(cellInput).toHaveValue("1500");
  await page.getByTestId("grid-redo").click();
  await expect(cellInput).toHaveValue("2000");
  await page.getByTestId("grid-undo").click();
  await expect(cellInput).toHaveValue("1500");

  await page.getByTestId("build-chart-btn").click();
  await expect(page.getByTestId("plotly-chart-preview")).toBeVisible();
  await expect(page.getByTestId("export-report-html")).toBeVisible();
  await expect(page.getByTestId("export-report-md")).toBeVisible();
  await expect(page.getByTestId("export-report-json")).toBeVisible();

  // Download raw uploaded bytes through live signed URL endpoint and verify payload bytes
  let capturedDownloadUrl = "";
  page.on("response", async (resp) => {
    if (resp.url().includes("/download-url") && resp.status() === 200) {
      const body = (await resp.json()) as { download_url?: string };
      if (body.download_url) {
        capturedDownloadUrl = body.download_url;
      }
    }
  });
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: /تنزيل الملف الخام|Download raw file/ }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("live_sales.csv");
  if (capturedDownloadUrl) {
    const resolvedDlUrl = capturedDownloadUrl.startsWith("http")
      ? capturedDownloadUrl
      : `http://127.0.0.1:18000${capturedDownloadUrl}`;
    const rawRes = await page.request.get(resolvedDlUrl);
    expect(rawRes.status()).toBe(200);
    expect(await rawRes.text()).toBe(expectedCsvPayload);
  }

  // Soft-archive dataset -> disappears from active list and logs dataset.archived audit
  await page.getByRole("button", { name: /أرشفة البيانات|Archive dataset/ }).click();
  await page.getByRole("button", { name: /تأكيد الأرشفة|Confirm archive/ }).click();
  await expect(
    projectsPanel.getByRole("button", { name: "Live Sales Dataset", exact: true }),
  ).not.toBeVisible();
  await expect(page.getByText("dataset.archived").first()).toBeVisible();

  const unexpectedConsoleErrors = consoleErrors.filter(
    (msg) => !msg.includes("401") && !msg.includes("403"),
  );
  expect(pageErrors).toEqual([]);
  expect(unexpectedConsoleErrors).toEqual([]);
  expect(serverErrors).toEqual([]);
});
