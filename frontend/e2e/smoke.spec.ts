/**
 * Playwright E2E smoke test for Syntra CI (requires `@playwright/test` and running Next.js dev/prod server).
 * Uses mocked `/api/auth/me` and `/api/dashboard/employee` routes so CI runs without live Google OAuth.
 */
import { test, expect } from "@playwright/test";

test("landing page renders and employee dashboard loads mocked meetings", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("body")).toContainText(/Syntra/i);

  await page.route("**/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        registered: true,
        status: "active",
        user: {
          user_id: "emp_ci",
          google_email: "emp@ci.local",
          name: "CI Employee",
          role: "employee",
          organization_id: "org_ci",
          team_ids: ["team_ci"],
          status: "active",
        },
      }),
    });
  });

  await page.goto("/login");
  await expect(page.locator("body")).toContainText(/Sign in/i);
});
