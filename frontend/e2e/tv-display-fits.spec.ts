import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { blockThirdParty } from "./r2";

// Nobody can scroll a wall screen: "Who's in" gives up rows until the page fits and counts the rest (screens-09-r2 F9).
const since = "2026-12-01T09:00:00Z";
const people = Array.from({ length: 12 }, (_, index) => ({ display_name: `Person ${index + 1}`, status: "visiting", since }));

for (const viewport of [{ width: 1280, height: 720 }, { width: 1080, height: 1920 }, { width: 720, height: 1280 }]) {
  test.describe(`who's in on ${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });

    test("twelve people fit, or the rest are counted on the screen", async ({ page }) => {
      await blockThirdParty(page);
      await page.route("**/public/makerspaces/*/presence/now/", route => route.fulfill({ json: people }));
      await page.goto(`/m/${SEED.slug}/now`);
      const list = page.getByRole("list", { name: "People here now" });
      await expect(list).toBeVisible({ timeout: 15_000 });
      expect(await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)).toBeLessThanOrEqual(12);
      const shown = await list.getByRole("listitem").count();
      if (shown < people.length) await expect(page.getByText(`and ${people.length - shown} more here now`)).toBeInViewport({ ratio: 1 });
    });
  });
}
