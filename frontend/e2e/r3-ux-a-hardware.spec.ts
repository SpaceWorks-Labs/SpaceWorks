import { expect, test as base } from "@playwright/test";

import { ownText, EVIDENCE_FIXTURE, SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, memberArea } from "./r2";
import { VIEWPORTS, expectNoPublicLeak, expectNoSideScroll, space } from "./r3-ux-a";

// UX-A journey: hardware. Browsing public inventory leaks nothing (hard rule F), self-checkout asks for
// evidence before a scan, a signed-out visitor is sent to sign in and back, the camera is not the only way
// to give a tool code, and a refused kit preview offers a new scan instead of a dead button.

const test = base.extend<{ checkedInMember: void }>({
  checkedInMember: async ({ request }, use) => {
    const staff = await StaffApi.open(request);
    await staff.installModules("presence");
    const member = await memberApi(request);
    const { active } = await member.get<{ active: boolean }>(`/public/${SEED.slug}/presence-sessions/current`);
    if (active) {
      await use();
      return;
    }
    const { user } = await staff.membershipOf();
    const presence = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
    const checkIn = await staff.call("POST", `${presence}/check-in`, {
      account_id: user.id, status: "visiting", duration_minutes: 60,
    });
    expect(checkIn.status).toBe(201);
    try {
      await use();
    } finally {
      const checkOut = await staff.call("POST", `${presence}/check-out`, { account_id: user.id });
      expect(checkOut.status).toBe(200);
    }
  },
});

test.beforeEach(async ({ page, request }) => {
  await blockThirdParty(page);
  const staff = await StaffApi.open(request);
  await staff.setFeatures(["inventory.self_checkout"]);
});

for (const [label, viewport] of VIEWPORTS) {
  test.describe(`hardware on ${label}`, () => {
    test.use({ viewport });

    test("the public catalogue and item page show the product and leak nothing", async ({ page }) => {
      await page.goto(space("inventory"));
      await expect(page.getByText(SEED.product).first()).toBeVisible({ timeout: 15_000 });
      await expectNoPublicLeak(page);
      await expectNoSideScroll(page);
      await page.getByRole("button", { name: `Open details for ${SEED.product}` }).first().click();
      await expect(page.getByRole("heading", { name: SEED.product }).first()).toBeVisible();
      await expectNoPublicLeak(page);
    });

    test("self-checkout asks for the tool photo before any scan", async ({ page, checkedInMember }) => {
      await memberArea(page);
      await page.goto(space("checkout"));
      await expect(page.getByRole("heading", { name: "Borrow or return a tool" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Scan QR" })).toBeDisabled();
      await expect(page.getByLabel("Or type the code on the label")).toHaveCount(0);
      await page.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
      await expect(page.getByText("Photo uploaded")).toBeVisible({ timeout: 20_000 });
      await expect(page.getByRole("button", { name: "Scan QR" })).toBeEnabled();
      await expect(page.getByLabel("Or type the code on the label")).toBeVisible();
      await expectNoSideScroll(page);
    });
  });
}

test("a signed-out visitor is sent to sign in and back to checkout", async ({ page }) => {
  await page.goto(space("checkout"));
  const link = page.getByRole("link", { name: "Sign in" });
  await expect(link).toBeVisible({ timeout: 15_000 });
  expect(await link.getAttribute("href")).toContain(`next=${encodeURIComponent(space("checkout"))}`);
});

test("return needs a photo and condition notes before the scan", async ({ page, checkedInMember }) => {
  await memberArea(page);
  await page.goto(space("checkout"));
  await page.getByRole("radio", { name: "Return" }).click();
  await expect(page.getByRole("button", { name: "Scan QR" })).toBeDisabled();
  await page.getByLabel("Return photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
  await expect(page.getByText("Photo uploaded")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("button", { name: "Scan QR" })).toBeDisabled();
  await page.getByLabel("Return condition notes").fill("Clean and working");
  await expect(page.getByRole("button", { name: "Scan QR" })).toBeEnabled();
});

test("a refused kit preview offers a new scan, and a typed code works", async ({ page, checkedInMember }) => {
  await memberArea(page);
  await page.goto(space("checkout"));
  await page.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
  await expect(page.getByRole("main").getByText("Photo uploaded", { exact: true })).toBeVisible({ timeout: 20_000 });
  const preview = page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/tools/checklist")
    && response.request().method() === "POST");
  await page.getByRole("textbox", { name: "Or type the code on the label", exact: true }).fill("not-a-real-tool");
  await page.getByRole("button", { name: "Use code", exact: true }).click();
  const refusal = await preview;
  expect(refusal.status()).toBe(404);
  expect(await refusal.json()).toMatchObject({ code: "not_found" });
  await expect(page.getByRole("button", { name: "Scan again", exact: true })).toBeEnabled({ timeout: 15_000 });
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("This item doesn't exist or you can't access it.");
});

test("the borrow panel's scan tab asks a signed-out visitor to sign in first", async ({ page }) => {
  await page.goto(space("inventory"));
  await expect(page.getByText(SEED.product).first()).toBeVisible({ timeout: 15_000 });
  const scanTab = page.getByRole("radio", { name: "Scan a tool" });
  if (await scanTab.count()) {
    await scanTab.click();
    await expect(ownText(page, /Sign in to check out or return a tool/)).toBeVisible();
    await expect(page.getByLabel("Issue photo", { exact: true })).toHaveCount(0);
  }
});
