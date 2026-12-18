import { expect, test } from "@playwright/test";
import { API_URL, SEED } from "../helpers";
import { blockThirdParty } from "../r2";
import { inspectGeometry } from "./geometry";
import { groups } from "./routes";

const utility = groups.flatMap(group => [...group.screens]).filter(screen => screen.project === "utility");
const charts = utility.find(screen => screen.path === "/__test/charts")!;
const control = utility.find(screen => screen.path === "/control/")!;
const views = [
  { width: 375, height: 812, colorScheme: "light" },
  { width: 768, height: 1024, colorScheme: "light" },
  { width: 1440, height: 900, colorScheme: "light" },
  { width: 1440, height: 900, colorScheme: "dark" },
] as const;
const kinds = ["multi_line", "heatmap", "funnel", "histogram", "bar", "line", "stacked_bar", "pie", "catalog"];

for (const [index, { colorScheme, ...viewport }] of views.entries()) {
  test.describe(`${viewport.width}×${viewport.height} ${colorScheme}`, () => {
    test.use({ viewport, colorScheme, reducedMotion: "reduce" });
    for (const kind of kinds) {
      test(`${charts.name} ${kind}`, async ({ page }) => {
        await blockThirdParty(page);
        await page.addInitScript(theme => localStorage.setItem("makerspace.theme", theme), colorScheme);
        expect((await page.goto(`${charts.path}?chart=${kind}`))?.status()).toBe(200);
        await expect(page.getByRole("heading", { name: charts.ready })).toBeVisible();
        await expect(page.getByRole("region", { name: "Chart fixture" }).locator("svg").first()).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        expect(await page.evaluate(inspectGeometry)).toEqual([]);
      });
    }

    test(control.name, async ({ page }, info) => {
      const account = SEED.overlap?.control;
      expect(account, "Run seed_e2e --overlap to create the control-plane superadmin").toBeDefined();
      await blockThirdParty(page);
      const origin = new URL(API_URL).origin;
      await page.goto(`${origin}${control.path}`);
      await expect(page).toHaveURL(/\/control\/login\//);
      await page.locator('input[name="username"]').fill(account!.username);
      await page.locator('input[name="password"]').fill(account!.password);
      await page.locator('form button[type="submit"], form input[type="submit"]').first().click();
      await expect(page).toHaveURL(/\/mfa\/control\//);
      const recovery = account!.recovery_codes[index * 2 + info.retry];
      expect(Boolean(recovery), "unused seeded recovery proof for this viewport").toBe(true);
      await page.getByLabel("Authenticator or recovery code").fill(recovery);
      const dashboard = page.waitForResponse(response => response.url() === `${origin}${control.path}`
        && response.request().method() === "GET");
      await page.getByRole("button", { name: "Verify", exact: true }).click();
      expect((await dashboard).status()).toBe(200);
      await expect(page).toHaveURL(`${origin}${control.path}`);
      await expect(page.getByTestId("control-home")).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      expect(await page.evaluate(inspectGeometry)).toEqual([]);
    });
  });
}
