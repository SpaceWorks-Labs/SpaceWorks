import { expect, test, type Page } from "@playwright/test";

import { API_URL, SEED } from "./helpers";
import { everyLook, type Look } from "./looks";
import { blockThirdParty } from "./r2";
import { space } from "./journeys/support-a";
import { manage } from "./journeys/superadmin";
import { PLATFORM, ownSpace } from "./journeys/support-b";

// Woku on the moments of docs/brand/README.md: never more than one, always still when motion is reduced, and
// nothing of the mascot before him.

test.beforeEach(async ({ page }) => {
  await blockThirdParty(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
});

/** Exactly one Woku, in this pose and the theme's own file, standing still and over no control. */
async function expectWoku(page: Page, pose: "lost-page" | "something-broke" | "nothing-here", theme: Look["theme"], kind: string = pose) {
  const woku = page.locator("[data-woku]");
  await expect(woku).toHaveCount(1, { timeout: 20_000 });
  await expect(woku).toHaveAttribute("data-woku", kind);
  const picture = woku.locator("img");
  await expect(picture).toHaveCount(1);
  await expect(picture).toHaveAttribute("src", new RegExp(`/brand/woku/${pose}${theme === "dark" ? "-dark" : ""}\\.webp$`));
  await expect(picture).toBeVisible();
  expect(await woku.evaluate((node) => node.getAnimations({ subtree: true }).filter((a) => a.playState === "running").length),
    "Woku moves under reduced motion").toBe(0);
  await expect(page.locator('[data-patch], img[src*="/patch" i], [style*="/patch" i]')).toHaveCount(0);
  await expect(page.getByText(/\bPatch\b/)).toHaveCount(0);
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const covered = await page.evaluate(() => {
    const art = document.querySelector("[data-woku] img")!.getBoundingClientRect();
    return [...document.querySelectorAll("button, a[href], input")].filter((control) => {
      const box = control.getBoundingClientRect();
      return box.width > 0 && box.height > 0 && art.left < box.right - 1 && art.right > box.left + 1
        && art.top < box.bottom - 1 && art.bottom > box.top + 1;
    }).map((control) => control.textContent?.trim());
  });
  expect(covered, "controls under Woku").toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 0));
}

test("the 404 page", async ({ page }) => {
  test.setTimeout(300_000);
  await page.goto("/e2e-no-such/page");
  await everyLook(page, async ({ theme, locale }) => {
    const title = locale === "de" ? "Wir konnten diese Seite nicht finden" : "We couldn't find that page";
    await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 20_000 });
    await expectWoku(page, "lost-page", theme, "pet");
    const pet = page.locator("[data-woku] img");
    const before = await pet.boundingBox();
    await page.mouse.move(5, 5);
    await page.mouse.move(300, 300);
    await page.waitForTimeout(500);
    expect(await pet.boundingBox(), "the pet stays put").toEqual(before);
    await expect(page.locator(".sw-woku-pet-sprite")).toHaveCount(0);
  });
});

// "Site unavailable" belongs to a site that serves one space. The dev stack serves many, so the page is told it is
// such a site and the server's answer about the space is the one under test.
for (const [status, pose] of [[404, "lost-page"], [500, "something-broke"]] as const) {
  test(`site unavailable on a ${status}`, async ({ page }) => {
    test.setTimeout(300_000);
    await page.route("**/config.js", (route) => route.fulfill({
      contentType: "application/javascript",
      body: 'window.__TENANT__ = Object.assign({}, window.__TENANT__, { tenantToken: "e2e-unavailable" });',
    }));
    await page.route((url) => url.origin === new URL(API_URL).origin && url.pathname.endsWith("/api/v1/bootstrap"), (route) => route.fulfill({
      status, contentType: "application/json", body: JSON.stringify({ detail: "E2E injected" }),
      headers: { "access-control-allow-origin": route.request().headers().origin ?? "*", "access-control-allow-credentials": "true" },
    }));
    await page.goto("/");
    await everyLook(page, async ({ theme, locale }) => {
      const title = locale === "de" ? "Website nicht verfügbar" : "Site unavailable";
      await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 30_000 });
      await expectWoku(page, pose, theme);
    });
  });
}

test("a search without a match", async ({ page }) => {
  test.setTimeout(300_000);
  await page.goto(space("inventory"));
  await expect(page.getByText(SEED.product).first()).toBeVisible({ timeout: 20_000 });
  await expect(page.locator("[data-woku]")).toHaveCount(0);
  await page.getByLabel("Search inventory").fill("zzzz-nothing-like-this");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("No matching items. Try another search.")).toBeVisible({ timeout: 15_000 });
  await everyLook(page, async ({ theme, locale }) => {
    await expect(page.getByText(locale === "de" ? "Keine passenden Artikel. Versuche eine andere Suche." : "No matching items. Try another search."))
      .toBeVisible({ timeout: 20_000 });
    await expectWoku(page, "lost-page", theme);
  });
});

test("an empty list, and then the same space paused", async ({ page, request }) => {
  test.setTimeout(600_000);
  const own = await ownSpace(request, "Since empty shelf");
  await own.api.patch(`/admin/makerspaces/${own.api.makerspaceId}`, { public_inventory_enabled: true });
  await page.goto(`/m/${own.slug}/inventory`);

  await test.step("nothing on the shelf", () => everyLook(page, async ({ theme, locale }) => {
    await expect(page.getByText(locale === "de" ? "Noch keine öffentlichen Artikel. Schau bald wieder vorbei." : "No public items yet. Check back soon."))
      .toBeVisible({ timeout: 20_000 });
    await expectWoku(page, "nothing-here", theme);
  }));

  // Pausing has no API: it is the platform operator's action, run here through its own service.
  const control = (call: string) => manage(["shell", "-c", `
import os
from apps.accounts.models import User
from apps.space_controls import services_access
actor = User.objects.get(username=os.environ["E2E_ACTOR"])
space_id = int(os.environ["E2E_SPACE"])
${call}
`], { E2E_ACTOR: PLATFORM.username, E2E_SPACE: String(own.api.makerspaceId) });
  control('services_access.suspend(actor, space_id, "E2E: checking the paused page")');
  try {
    await page.reload();
    await test.step("the paused page", () => everyLook(page, async ({ theme, locale }) => {
      const title = locale === "de" ? "Dieser Space ist pausiert" : "This space is paused";
      await expect(page.getByRole("heading", { name: title })).toBeVisible({ timeout: 20_000 });
      await expectWoku(page, "nothing-here", theme);
    }));
  } finally {
    control("services_access.unsuspend(actor, space_id)");
  }
});
