import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { DESK, PHONE, TABLET } from "./journeys/support-a";
import { expectNoSideScroll } from "./r3-ux-a";
import { inspectGeometry } from "./ui-overlap/geometry";

// One screen, every way it is seen: phone, tablet and desktop, light and dark, English and German. The theme and
// the language are the choices the app itself stores, so a reload is all it takes and nobody signs in twice.

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const SIZES = [["phone", PHONE], ["tablet", TABLET], ["desktop", DESK]] as const;

export type Look = { size: "phone" | "tablet" | "desktop"; theme: "light" | "dark"; locale: "en" | "de" };

async function choose(page: Page, theme: Look["theme"], locale: Look["locale"]) {
  await page.evaluate(([nextTheme, nextLocale]) => {
    localStorage.setItem("makerspace.theme", nextTheme);
    localStorage.setItem("spaceworks.locale", nextLocale);
  }, [theme, locale]);
}

/** No sideways scroll, no button under another thing, and no WCAG finding (contrast included). */
export async function expectSound(page: Page) {
  // Cards fade in; axe would measure the half-faded colours.
  await expect(page.locator(".sw-stagger")).toHaveCount(0);
  await expectNoSideScroll(page);
  const covered = (await page.evaluate(inspectGeometry))
    .filter((finding) => ["document-overflow", "obscured-control", "overlapping-controls"].includes(finding.rule));
  expect(covered, "covered or overlapping controls").toEqual([]);
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  expect(results.violations, results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`).join("\n")).toEqual([]);
}

/**
 * Runs `check` on the open page in all twelve looks, then leaves it in light English on a desktop. `check` waits
 * for the screen's own words first, so the soundness checks never measure a loading page.
 */
export async function everyLook(page: Page, check: (look: Look) => Promise<void>) {
  for (const [size, viewport] of SIZES) {
    for (const theme of ["light", "dark"] as const) {
      for (const locale of ["en", "de"] as const) {
        await test.step(`${size}, ${theme}, ${locale}`, async () => {
          await page.setViewportSize(viewport);
          await choose(page, theme, locale);
          await page.reload();
          await expect(page.locator("html")).toHaveAttribute("lang", locale);
          await check({ size, theme, locale });
          await expect(page.locator("html")).toHaveClass(theme === "dark" ? /\bdark\b/ : /^(?!.*\bdark\b)/);
          await expectSound(page);
        });
      }
    }
  }
  await page.setViewportSize(DESK);
  await choose(page, "light", "en");
  await page.reload();
}
