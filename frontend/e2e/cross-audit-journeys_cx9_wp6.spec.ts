import { expect, test } from "@playwright/test";
import { SEED } from "./helpers";

// area_frontend_shell: real public search/privacy across phone/desktop and both themes.
for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
  for (const theme of ["light", "dark"] as const) {
    test(`${viewport.width}px ${theme}: keyboard search restores the public item without private handover data`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.addInitScript((mode) => localStorage.setItem("makerspace.theme", mode), theme);
      await page.goto(`/m/${SEED.slug}/inventory`);
      await expect(page.getByText(SEED.product).first()).toBeVisible();
      await expect(page.locator("html")).toHaveClass(theme === "dark" ? /\bdark\b/ : /^(?!.*\bdark\b)/);
      for (const phase of ["initial", "empty", "restored"]) {
        const search = page.getByLabel("Search inventory");
        if (phase !== "initial") {
          await search.fill(phase === "empty" ? "CX9 لا يوجد 🔧" : SEED.product);
          await search.press("Enter");
        }
        if (phase === "empty") await expect(page.getByText(SEED.product)).toHaveCount(0);
        else await expect(page.getByText(SEED.product).first()).toBeVisible();
        const html = await page.content();
        for (const privateValue of [SEED.secretLocation, SEED.boxCode, SEED.boxLabel]) {
          expect(html).not.toContain(privateValue);
        }
      }
    });
  }
}
