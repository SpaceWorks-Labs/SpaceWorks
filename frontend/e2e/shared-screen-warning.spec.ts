import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { blockThirdParty } from "./r2";

// The press that closes "Are you still there?" must never reach the button underneath (screens-09-r3 F2).
test.use({ hasTouch: true, viewport: { width: 820, height: 1180 } });

test("Keep working never presses what is under the warning, by touch, mouse or Enter", async ({ page }) => {
  await blockThirdParty(page);
  await page.clock.install();
  await page.addInitScript(slug => sessionStorage.setItem("spaceworks.public-desk", `/kiosk/${slug}`), SEED.slug);
  await page.goto(`/m/${SEED.slug}`);
  await expect(page.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
  await page.evaluate(() => {
    const button = Object.assign(document.createElement("button"), { type: "button", id: "underneath", textContent: "Submit request" });
    button.style.cssText = "position:fixed;inset:0;z-index:900";
    button.addEventListener("click", () => { button.dataset.pressed = "yes"; });
    document.getElementById("root")!.append(button);
  });
  const underneath = page.locator("#underneath");
  const keep = page.getByRole("button", { name: "Keep working" });
  for (const press of [() => keep.tap(), () => keep.click(), () => page.keyboard.press("Enter", { delay: 50 })]) {
    await underneath.evaluate(node => (node as HTMLElement).focus());
    await page.clock.runFor(4 * 60_000 + 35_000);
    await expect(keep).toBeFocused();
    await press();
    await expect(keep).toBeHidden();
    await expect(underneath).not.toHaveAttribute("data-pressed", "yes");
  }
});
