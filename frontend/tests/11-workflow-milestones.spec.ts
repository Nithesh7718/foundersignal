import { test, expect } from "@playwright/test";

const API_BASE = "http://127.0.0.1:8000/api/v1";

test.describe("11 - Workflow Milestones: Auto-Extract Settings, Bulk Triage & Founder Digest", () => {
  let userToken: string;
  let workspaceId: string;

  test.beforeEach(async ({ page }) => {
    const rand = Math.floor(Math.random() * 100000);
    await page.goto("/register", { waitUntil: "networkidle" });
    await page.fill("#full_name", "Milestone Founder");
    await page.fill("#email", `milestone_${Date.now()}_${rand}@testsignal.com`);
    await page.fill("#password", "Password123!");
    await page.getByRole("button", { name: "Create account" }).click();
    await page.waitForURL("**/conversations", { timeout: 15000 });

    userToken = (await page.evaluate(() => localStorage.getItem("foundersignal_token"))) || "";
    workspaceId =
      (await page.evaluate(() => localStorage.getItem("foundersignal_active_workspace"))) || "";
    expect(userToken).toBeTruthy();
    expect(workspaceId).toBeTruthy();
  });

  test("Settings: auto-extract commitments toggle persists across reload", async ({ page }) => {
    await page.goto("/settings", { waitUntil: "networkidle" });
    const toggle = page.locator("[data-testid='workspace-auto-extract-toggle']");
    await expect(toggle).toBeVisible();
    await expect(toggle).toBeChecked();

    await toggle.uncheck();
    await page.locator("[data-testid='save-workspace-btn']").click();
    await expect(page.locator("[data-testid='settings-success-alert']")).toBeVisible();

    await page.reload({ waitUntil: "networkidle" });
    await expect(page.locator("[data-testid='workspace-auto-extract-toggle']")).not.toBeChecked();
  });

  test("Conversation Triage: bulk approve and approve-with-edits work end-to-end", async ({
    page,
    request,
  }) => {
    const convRes = await request.post(`${API_BASE}/workspaces/${workspaceId}/conversations`, {
      headers: { Authorization: `Bearer ${userToken}` },
      data: { title: "Sprint Triage Meeting", conversation_type: "meeting" },
    });
    expect(convRes.ok()).toBeTruthy();
    const convId = (await convRes.json()).id;

    for (const item of [
      {
        title: "Ship investor dashboard",
        source_quote: "I will ship the investor dashboard by Friday.",
        signal_category: "commitment",
        extracted_deadline_text: "Friday",
      },
      {
        title: "Resolve billing webhook blocker",
        source_quote: "Billing webhook retries are blocking enterprise onboarding.",
        signal_category: "blocker",
      },
      {
        title: "Adopt weekly launch cadence",
        source_quote: "We decided to adopt a weekly launch cadence.",
        signal_category: "decision",
      },
    ]) {
      const cRes = await request.post(
        `${API_BASE}/workspaces/${workspaceId}/conversations/${convId}/commitments`,
        {
          headers: { Authorization: `Bearer ${userToken}` },
          data: item,
        }
      );
      expect(cRes.ok()).toBeTruthy();
    }

    await page.goto(`/conversations/${convId}`, { waitUntil: "networkidle" });
    await expect(page.locator("[data-testid='commitments-list']")).toBeVisible();

    // Approve first item via Save & Approve with due date
    await page.locator("[data-testid^='edit-commitment-btn-']").first().click();
    await page.locator("[data-testid='save-and-approve-btn']").click();
    await expect(page.locator("[data-testid='badge-confirmed']")).toHaveCount(1);

    // Bulk approve remaining 2 pending items
    await page.getByRole("button", { name: /Select All Pending/i }).click();
    await page.locator("[data-testid='bulk-approve-btn']").click();
    await expect(page.locator("[data-testid='badge-confirmed']")).toHaveCount(3);
  });

  test("Dashboard: Founder Operating Digest surfaces recurring threads and synthesizes audio", async ({
    page,
    request,
  }) => {
    const conv1 = (
      await (
        await request.post(`${API_BASE}/workspaces/${workspaceId}/conversations`, {
          headers: { Authorization: `Bearer ${userToken}` },
          data: { title: "Sync Alpha", conversation_type: "meeting" },
        })
      ).json()
    ).id;
    const conv2 = (
      await (
        await request.post(`${API_BASE}/workspaces/${workspaceId}/conversations`, {
          headers: { Authorization: `Bearer ${userToken}` },
          data: { title: "Sync Beta", conversation_type: "meeting" },
        })
      ).json()
    ).id;

    await request.post(
      `${API_BASE}/workspaces/${workspaceId}/conversations/${conv1}/commitments`,
      {
        headers: { Authorization: `Bearer ${userToken}` },
        data: {
          title: "Complete SOC2 audit evidence",
          source_quote: "I will complete SOC2 audit evidence this week.",
          signal_category: "blocker",
        },
      }
    );
    await request.post(
      `${API_BASE}/workspaces/${workspaceId}/conversations/${conv2}/commitments`,
      {
        headers: { Authorization: `Bearer ${userToken}` },
        data: {
          title: "Complete SOC2 audit evidence checklist",
          source_quote: "We still need to complete SOC2 audit evidence checklist.",
          signal_category: "commitment",
        },
      }
    );

    await page.goto("/", { waitUntil: "networkidle" });
    const briefingCard = page.locator("[data-testid='founder-briefing-card']");
    await expect(briefingCard).toBeVisible();
    await expect(briefingCard.getByText("1 Blockers")).toBeVisible();
    await expect(briefingCard.getByText("2 meetings")).toBeVisible();

    await page.locator("[data-testid='play-briefing-audio-btn']").click();
    await expect(briefingCard.locator("audio")).toBeVisible({ timeout: 10000 });
  });
});
