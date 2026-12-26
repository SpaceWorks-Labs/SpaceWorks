import { expect, test } from "@playwright/test";

import { API_URL } from "../helpers";
import { blockThirdParty } from "../r2";
import { DESK } from "./support-a";
import { controlSignIn, disableAccounts, newMaskedPerson, newSuperadmin } from "./superadmin";

// J40: searching /control/ by an e-mail address needs an open personal-data window (decision 2370): nothing without
// one, found with one (after a recent identity check), nothing again once closed, and both are in the audit log.

test("searching /control/ by address needs an open personal-data window, and the window is audited", async ({ page }) => {
  test.setTimeout(180_000);
  const account = newSuperadmin();
  const person = newMaskedPerson();
  const origin = new URL(API_URL).origin;
  const users = `${origin}/control/accounts/user/`;
  const found = page.locator('input[name="_selected_action"]');
  const notice = page.getByText("Names, addresses and phone numbers were searched only where you have an open personal data window.");
  const searchFor = async (text: string) => {
    await page.goto(users);
    const search = page.locator('input[name="q"]');
    await search.fill(text);
    await search.press("Enter");
    await expect(page).toHaveURL(/[?&]q=/);
  };
  const expectRefused = async () => {
    await searchFor(person.email);
    await expect(notice).toBeVisible();
    await expect(found).toHaveCount(0);
  };

  try {
    await page.setViewportSize(DESK);
    await blockThirdParty(page);
    await controlSignIn(page, account, account.codes[0]);

    await test.step("without a window the address finds nobody", async () => {
      await expectRefused();
      await searchFor(person.username);
      await expect(found).toHaveCount(1);
      await expect(page.getByRole("row").filter({ hasText: person.username })).not.toContainText(person.email);
    });

    await test.step("opening a window asks for a recent identity check first", async () => {
      const reveal = `${users}${person.id}/pii-reveal/`;
      const open = async () => {
        await page.getByLabel(/^Reason/).fill("End to end check of the personal data window");
        await page.getByRole("button", { name: "Reveal for 30 minutes" }).click();
      };
      await page.goto(reveal);
      await open();
      await expect(page).toHaveURL(/\/mfa\/reauth\//);
      await page.getByLabel("Current password").fill(account.password);
      await page.getByLabel("Authenticator code or recovery code").fill(account.codes[1]);
      await page.getByRole("button", { name: "Verify identity" }).click();
      await expect(page).toHaveURL(reveal);
      await open();
      await expect(page.getByText("Personal data is visible for 30 minutes.")).toBeVisible();
    });

    await test.step("with the window the address finds the person", async () => {
      await searchFor(person.email);
      await expect(found).toHaveCount(1);
      await expect(page.getByRole("row").filter({ hasText: person.username })).toContainText(person.email);
    });

    await test.step("closing the window hides the person again", async () => {
      await page.goto(`${origin}/control/accounts/platformpiiaccessgrant/`);
      await page.getByRole("row").filter({ hasText: person.username }).locator('input[name="_selected_action"]').check();
      await page.locator('select[name="action"]').selectOption("close_own_windows");
      await page.getByRole("button", { name: "Run", exact: true }).click();
      await expect(page.getByText("Closed 1 window(s).")).toBeVisible();
      await expectRefused();
    });

    await test.step("opening and closing are in the audit log", async () => {
      for (const action of ["platform.pii_access_opened", "platform.pii_access_closed"]) {
        await page.goto(`${origin}/control/audit/auditlog/?${new URLSearchParams({ q: action })}`);
        const entry = page.getByRole("row").filter({ hasText: action })
          .filter({ has: page.getByRole("cell", { name: String(person.id), exact: true }) });
        await expect(entry.first()).toBeVisible();
      }
    });
  } finally {
    disableAccounts(account.username, person.username);
  }
});
