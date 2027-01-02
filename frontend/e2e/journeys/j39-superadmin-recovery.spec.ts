import { expect, test } from "@playwright/test";

import { API_URL } from "../helpers";
import { blockThirdParty } from "../r2";
import { DESK } from "./support-a";
import { controlSignIn, disableAccounts, manage, newSuperadmin } from "./superadmin";

// J39: a superadmin who lost every second factor. The command on the server prints a one-time link; the link signs in
// once, the second use is refused, and the sessions from before are gone.

test("a recovery link from the server signs a superadmin in once and ends the old sessions", async ({ page, browser }, info) => {
  test.setTimeout(180_000);
  const account = newSuperadmin();
  const origin = new URL(API_URL).origin;
  const newBrowser = async () => {
    const context = await browser.newContext({ baseURL: info.project.use.baseURL, viewport: DESK });
    const tab = await context.newPage();
    await blockThirdParty(tab);
    return { context, tab };
  };
  const open: Awaited<ReturnType<typeof newBrowser>>[] = [];
  try {
    await page.setViewportSize(DESK);
    await blockThirdParty(page);
    await test.step("the superadmin is signed in before the recovery", async () => {
      await controlSignIn(page, account, account.codes[0]);
    });

    let link = "";
    await test.step("the server command prints a link", async () => {
      const printed = manage(["recover_superadmin", account.username, "--yes"]);
      expect(printed).toContain("It works once");
      const secret = printed.match(/\/security\/not-me#signin=(\S+)/)?.[1];
      expect(secret, "the link in the command output").toBeTruthy();
      link = `/security/not-me#signin=${secret}`;
    });

    await test.step("the session from before is gone", async () => {
      await page.goto(`${origin}/control/`);
      await expect(page).toHaveURL(/\/control\/login\//);
    });

    await test.step("the link signs in", async () => {
      const first = await newBrowser();
      open.push(first);
      await first.tab.goto(link);
      await expect(first.tab.getByRole("heading", { name: "Sign in with your one-time link" })).toBeVisible();
      await first.tab.getByRole("button", { name: "Sign in", exact: true }).click();
      await expect(first.tab).toHaveURL(/\/mfa\?context=platform/);
    });

    await test.step("the second use is refused", async () => {
      const second = await newBrowser();
      open.push(second);
      await second.tab.goto(link);
      const answered = second.tab.waitForResponse((response) => response.url().endsWith("/auth/security-alerts/sign-in"));
      await second.tab.getByRole("button", { name: "Sign in", exact: true }).click();
      expect((await answered).status()).toBe(400);
      await expect(second.tab.getByRole("alert")).toContainText("This link was already used or has expired.");
      await expect(second.tab).toHaveURL(/\/security\/not-me$/);
    });
  } finally {
    for (const { context } of open) await context.close();
    disableAccounts(account.username);
  }
});
