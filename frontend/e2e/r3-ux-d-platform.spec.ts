import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole } from "./r2";

declare const process: { env: Record<string, string | undefined> };

// UX-D (1.0.0 UI/UX audit, scope 1): the superadmin's platform journeys. The seed has no known superadmin
// password, so these run when the stack provides one (E2E_SUPERADMIN_USERNAME / E2E_SUPERADMIN_PASSWORD)
// and skip with that reason otherwise. Nothing here archives, purges or pauses the shared seed space:
// destructive steps stop at their confirmation and are cancelled, which is the refusal path under test.

const SUPERADMIN = { username: process.env.E2E_SUPERADMIN_USERNAME ?? "", password: process.env.E2E_SUPERADMIN_PASSWORD ?? "" };

async function platformSignIn(page: Page, path: string) {
  await page.goto(`${path}${path.includes("?") ? "&" : "?"}context=platform`);
  await page.getByLabel("Username or email").fill(SUPERADMIN.username);
  await page.getByLabel("Password", { exact: true }).fill(SUPERADMIN.password);
  await page.getByRole("button", { name: /Sign in/ }).click();
  await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 20_000 });
}

const noHorizontalScroll = async (page: Page) => {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "no horizontal page scroll").toBeLessThanOrEqual(1);
};

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

for (const viewport of [{ width: 375, height: 812 }, { width: 1280, height: 900 }]) {
  test.describe(`platform console at ${viewport.width}px`, () => {
    test.use({ viewport });
    test.skip(!SUPERADMIN.username || !SUPERADMIN.password, "set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD to run the platform journeys");

    test("Spaces: health cards, Create space, and a lifecycle action that is confirmed before anything happens", async ({ page }) => {
      await platformSignIn(page, "/admin/platform-spaces");
      await expect(page.getByRole("button", { name: /Create (makerspace|space)/ })).toBeVisible();
      await expect(page.getByText(SEED.makerspaceName).first()).toBeVisible();
      await noHorizontalScroll(page);
      // Archive now asks first, says what happens, and Cancel leaves the space as it was.
      const archive = page.getByRole("button", { name: new RegExp(`Archive.*${SEED.makerspaceName}|Archive now`) }).first();
      if (await archive.count()) {
        await archive.click();
        const dialog = page.getByRole("dialog");
        await expect(dialog).toBeVisible();
        await dialog.getByRole("button", { name: "Cancel" }).click();
        await expect(dialog).toHaveCount(0);
      }
    });

    test("a network failure on the Spaces list shows our words and recovers with Retry", async ({ page }) => {
      await platformSignIn(page, "/admin/platform-dashboard");
      await page.route("**/api/v1/admin/platform/space-health**", route => route.abort("internetdisconnected"));
      await page.goto("/admin/platform-spaces?context=platform");
      await expect(page.getByText(/couldn't reach the server|Couldn't load/i).first()).toBeVisible();
      await expect(page.getByText("Failed to fetch")).toHaveCount(0);
      await page.unroute("**/api/v1/admin/platform/space-health**");
      await page.getByRole("button", { name: /Retry|Try again/ }).first().click();
      await expect(page.getByText(SEED.makerspaceName).first()).toBeVisible();
    });

    test("sign-in methods: switching a way in off is confirmed with who it affects, and Cancel keeps it", async ({ page }) => {
      await platformSignIn(page, "/admin/platform?section=sign-in");
      const password = page.getByRole("checkbox", { name: "Password sign-in" });
      await expect(password).toBeVisible();
      test.skip(!(await password.isChecked()), "password sign-in is already off on this stack");
      await password.uncheck();
      await page.getByRole("button", { name: "Save" }).last().click();
      const dialog = page.getByRole("dialog", { name: "Turn off these ways to sign in?" });
      await expect(dialog).toContainText("Password sign-in");
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(dialog).toHaveCount(0);
    });

    test("platform search reaches platform settings by a synonym (Clerk)", async ({ page }) => {
      await platformSignIn(page, `/m/${SEED.slug}/admin/dashboard`);
      await page.keyboard.press("Control+k");
      await page.getByRole("combobox").fill("clerk");
      await page.getByRole("option", { name: /Settings: Sign-in providers and methods/ }).click();
      await expect(page).toHaveURL(/\/admin\/platform\?section=sign-in/);
    });

    test("data & recovery and the overview open without choosing a space", async ({ page }) => {
      await platformSignIn(page, "/admin/platform-data");
      await expect(page.getByRole("heading", { name: /Data & recovery/ }).first()).toBeVisible();
      await page.goto("/admin/platform-dashboard?context=platform");
      await expect(page.getByText(/\(UTC days\)|Working out the totals/).first()).toBeVisible({ timeout: 20_000 });
      await noHorizontalScroll(page);
    });
  });
}

test("a Space Manager cannot reach the platform console, and is told so instead of seeing a broken page", async ({ page }) => {
  await staffConsole(page, "dashboard");
  await page.goto("/admin/platform-spaces");
  await expect(page.getByRole("button", { name: /Create (makerspace|space)/ })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Spaces", level: 1 })).toHaveCount(0);
});

test("the two-key archive: a Space Manager's request waits for the platform, and a decline needs a note", async ({ page, request }) => {
  test.skip(!SUPERADMIN.username || !SUPERADMIN.password, "set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD to run the platform journeys");
  const staff = await StaffApi.open(request);
  const asked = await staff.call("POST", `/admin/makerspace/${staff.makerspaceId}/archive-requests`, { reason: "UX-D e2e: please decline" }, false);
  test.skip(asked.status >= 400 && asked.status !== 409, `archive requests are refused here (${asked.status})`);
  await platformSignIn(page, "/admin/platform-spaces#requests");
  const decline = page.getByRole("button", { name: new RegExp(`Decline the archive request of ${SEED.makerspaceName}`) }).first();
  await expect(decline).toBeVisible();
  await decline.click();
  const confirm = page.getByRole("button", { name: "Decline request" });
  await expect(confirm).toBeDisabled();
  await page.getByRole("textbox", { name: "Note" }).fill("Declined by the UX-D e2e run");
  await confirm.click();
  await expect(page.getByText("Archive request declined.")).toBeVisible();
});
