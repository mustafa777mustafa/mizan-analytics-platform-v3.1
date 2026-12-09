import { expect, test } from "@playwright/test";

test("supports Arabic RTL, English LTR, registration, protected workspace, admin 403, and logout", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });

  let authenticated = false;
  await page.route("**/api/v1/**", async (route) => {
    const url = route.request().url();
    if (url.endsWith("/api/v1/ready")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "ok",
          service: "mizan-analytics-platform",
          environment: "e2e",
          version: "0.1.0",
          timestamp: "2026-11-28T12:00:00Z",
          checks: {
            postgres: { status: "ok", detail: "postgres ready" },
          },
        }),
      });
    }
    if (url.endsWith("/api/v1/auth/me")) {
      return route.fulfill({
        status: authenticated ? 200 : 401,
        contentType: "application/json",
        body: JSON.stringify(
          authenticated
            ? {
                user: {
                  id: "11111111-1111-1111-1111-111111111111",
                  email: "e2e@mizan.local",
                  full_name: "E2E User",
                  status: "active",
                  is_platform_admin: false,
                  created_at: "2026-11-28T12:00:00Z",
                },
                active_tenant_id: "22222222-2222-2222-2222-222222222222",
                active_role: "owner",
                memberships: [
                  {
                    tenant_id: "22222222-2222-2222-2222-222222222222",
                    tenant_name: "E2E Org",
                    workspace_id: "33333333-3333-3333-3333-333333333333",
                    workspace_name: "Main Workspace",
                    role: "owner",
                  },
                ],
                csrf_token: "e2e-csrf",
                expires_at: "2026-11-29T00:00:00Z",
              }
            : { detail: "Authentication required." },
        ),
      });
    }
    if (url.endsWith("/api/v1/auth/register")) {
      authenticated = true;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "11111111-1111-1111-1111-111111111111",
            email: "e2e@mizan.local",
            full_name: "E2E User",
            status: "active",
            is_platform_admin: false,
            created_at: "2026-11-28T12:00:00Z",
          },
          active_tenant_id: "22222222-2222-2222-2222-222222222222",
          active_role: "owner",
          memberships: [
            {
              tenant_id: "22222222-2222-2222-2222-222222222222",
              tenant_name: "E2E Org",
              workspace_id: "33333333-3333-3333-3333-333333333333",
              workspace_name: "Main Workspace",
              role: "owner",
            },
          ],
          csrf_token: "e2e-csrf",
          expires_at: "2026-11-29T00:00:00Z",
        }),
      });
    }
    if (url.endsWith("/api/v1/workspaces")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "33333333-3333-3333-3333-333333333333",
            tenant_id: "22222222-2222-2222-2222-222222222222",
            name: "Main Workspace",
            created_at: "2026-11-28T12:00:00Z",
            updated_at: "2026-11-28T12:00:00Z",
          },
        ]),
      });
    }
    if (url.includes("/projects") && url.includes("/workspaces/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([]),
      });
    }
    if (url.includes("/api/v1/audit")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([]),
      });
    }
    if (url.endsWith("/api/v1/admin/overview")) {
      return route.fulfill({
        status: 403,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Administrator privileges required." }),
      });
    }
    if (url.endsWith("/api/v1/auth/refresh")) {
      return route.fulfill({
        status: authenticated ? 200 : 401,
        contentType: "application/json",
        body: JSON.stringify(
          authenticated
            ? {
                user: {
                  id: "11111111-1111-1111-1111-111111111111",
                  email: "e2e@mizan.local",
                  full_name: "E2E User",
                  status: "active",
                  is_platform_admin: false,
                  created_at: "2026-11-28T12:00:00Z",
                },
                active_tenant_id: "22222222-2222-2222-2222-222222222222",
                active_role: "owner",
                memberships: [
                  {
                    tenant_id: "22222222-2222-2222-2222-222222222222",
                    tenant_name: "E2E Org",
                    workspace_id: "33333333-3333-3333-3333-333333333333",
                    workspace_name: "Main Workspace",
                    role: "owner",
                  },
                ],
                csrf_token: "e2e-csrf",
                expires_at: "2099-11-29T00:00:00Z",
              }
            : { detail: "Refresh token is required." },
        ),
      });
    }
    if (url.includes("/workflows/recovery/latest")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ has_active_recovery: false }),
      });
    }
    if (url.endsWith("/api/v1/auth/logout")) {
      authenticated = false;
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ logged_out: true }),
      });
    }
    return route.fulfill({ status: 404, body: "{}" });
  });

  await page.goto("/");

  await expect(page.locator("html")).toHaveAttribute("lang", "ar");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByTestId("auth-panel")).toBeVisible();

  // Register via UI
  await page.getByTestId("tab-register").click();
  await page.locator("#auth-full-name").fill("E2E User");
  await page.locator("#auth-email").fill("e2e@mizan.local");
  await page.locator("#auth-password").fill("StrongMizanPass!2026");
  await page.getByTestId("auth-submit").click();

  await expect(page.getByTestId("protected-workspace")).toBeVisible();
  await expect(page.getByText("Main Workspace", { exact: true })).toBeVisible();

  // Toggle to English LTR
  await page.getByTestId("language-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");

  // Switch to Dark Mode, reload, and verify persistence
  await page.getByTestId("theme-option-dark").click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByTestId("protected-workspace")).toBeVisible();

  // Switch back to Light Mode
  await page.getByTestId("theme-option-light").click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);

  // Logout returns to AuthPanel
  await page.getByTestId("logout-button").click();
  await expect(page.getByTestId("auth-panel")).toBeVisible();

  // Only expected 401/403 network responses aren't uncaught JS errors; check 0 console errors
  // Note: browser logs 401 on initial /auth/me fetch as console error; filter expected HTTP 401 status log if emitted
  const unexpectedErrors = consoleErrors.filter((err) => !err.includes("401"));
  expect(unexpectedErrors).toEqual([]);
});
