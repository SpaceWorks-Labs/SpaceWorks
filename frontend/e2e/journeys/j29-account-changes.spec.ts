import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { alerts, ownText } from "../helpers";
import { watchConsoleMail } from "../consoleMail";
import { StaffApi, memberApi, type Account } from "../r2";
import { ensureRecentAuthentication } from "../ui-overlap/seedResources";
import { DESK, PHONE, apiUrl, expectNoSideScroll, expectPlainWords, newMember, newPerson, platformApi, space, wrongCode } from "./support-a";
import { confirmIdentity, mailTexts, memberPage, requireLocalStack } from "./support-b";

// J29, account changes and other ways in. r3-edit-account.spec.ts covers the profile and the session list,
// r3-ux-a-sign-in.spec.ts the sign-in page. Changing the email address is not here: the product has no such step.
// Linking a phone or a Google/Apple/OIDC account needs a real provider and a person at its sign-in page.

test.setTimeout(240_000);
test.beforeAll(() => requireLocalStack());
const NEW_PASSWORD = "Journey-Silver-Anvil-58!";
const signIn = (request: APIRequestContext, account: Account, password = account.password) =>
  request.post(apiUrl("/auth/login"), { data: { username: account.email, password } });

/** The six digits of an account link mail, which stand inside a sentence. */
async function linkCode(email: string, since: Date): Promise<string> {
  let code = "";
  await expect.poll(() => { code = mailTexts(email, "Your Space Works account link code", since).at(-1)?.match(/ is (\d{6})\./)?.[1] ?? ""; return code; },
    { message: `the link code for ${email}`, timeout: 30_000 }).not.toBe("");
  return code;
}
const dialog = (page: Page) => page.getByRole("dialog", { name: "Link your staff account" });

test("two accounts of one person become one, after a code from each mailbox", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  const keep = await newMember(staff, "Keeper");
  const old = await newMember(staff, "Old account");
  const page = await memberPage(browser, keep, "account?section=security", PHONE);
  const link = dialog(page);
  await page.getByRole("button", { name: "Link an account" }).click();
  await expect(link.getByRole("button", { name: "Continue" })).toBeDisabled();

  await test.step("an address nobody has gets the same answer, and the codes never fit", async () => {
    await link.getByLabel("Username or email of the other account").fill(`nobody-${Date.now()}@e2e.local`);
    await link.getByRole("radio", { name: /^Codes sent to both emails/ }).check();
    await link.getByRole("button", { name: "Continue" }).click();
    await expect(link.getByText(/is an account we can link, we've emailed it a code/)).toBeVisible({ timeout: 15_000 });
    await link.getByLabel("Code sent to this account's email").fill("123456");
    await link.getByLabel("Code sent to the other account's email").fill("654321");
    await link.getByRole("button", { name: "Verify" }).click();
    await expectPlainWords(link.getByRole("alert").first());
    await link.getByRole("button", { name: "Back" }).click();
  });

  const since = new Date();
  await test.step("the right account, one wrong code, then both right ones", async () => {
    await link.getByLabel("Username or email of the other account").fill(old.account.email);
    await link.getByRole("button", { name: "Continue" }).click();
    const [mine, theirs] = [await linkCode(keep.account.email, since), await linkCode(old.account.email, since)];
    await link.getByLabel("Code sent to this account's email").fill(mine);
    await link.getByLabel("Code sent to the other account's email").fill(wrongCode(theirs));
    await link.getByRole("button", { name: "Verify" }).click();
    await expectPlainWords(link.getByRole("alert").first());
    await link.getByLabel("Code sent to this account's email").fill(mine);
    await link.getByLabel("Code sent to the other account's email").fill(theirs);
    await link.getByRole("button", { name: "Verify" }).click();
    await expect(link.getByRole("button", { name: "Continue to confirm" })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(page);
  });

  await test.step("nothing has moved until the box is ticked and confirmed", async () => {
    expect((await signIn(request, old.account)).ok()).toBe(true);
    await link.getByRole("button", { name: "Continue to confirm" }).click();
    const confirm = link.getByRole("button", { name: "Link accounts" });
    await expect(confirm).toBeDisabled();
    await link.getByLabel("I understand the other account stops signing in and this can't be undone").check();
    await confirm.click();
    await confirmIdentity(page, keep.account, async () => {
      if (await confirm.isVisible()) await confirm.click();
      await expect(page.getByText("Accounts linked").first()).toBeVisible({ timeout: 20_000 });
    });
    expect((await signIn(request, old.account)).ok(), "the old account no longer signs in").toBe(false);
    expect((await signIn(request, keep.account)).ok()).toBe(true);
    expect(mailTexts(keep.account.email, "Your Space Works accounts were linked", since).length).toBe(1);
  });
  await page.context().close();
});

test("a deleted account comes back from the mailed link, once, with its old rights still gone", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "Returner");
  const api = await memberApi(request, person.account, staff.makerspaceId);
  await ensureRecentAuthentication(api, person.account);
  await api.post("/auth/account/deletion", { confirm: "DELETE" });
  expect((await signIn(request, person.account)).ok()).toBe(false);

  const page = await newPerson(browser, PHONE);
  await page.goto("/account/restore");
  await expect(page.getByRole("button", { name: "Restore account" }), "no link, no way in").toBeDisabled();
  const mail = watchConsoleMail(person.account.email, "Restore your Space Works account");
  await page.goto("/reset-password");
  await page.getByLabel("Email", { exact: true }).fill(person.account.email);
  await page.getByRole("button", { name: "Request recovery code" }).click();
  const link = await mail.link("/account/restore");
  await page.goto(link);
  await expect(page, "the secret leaves the address bar").not.toHaveURL(/token/);
  await page.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
  await expectNoSideScroll(page);
  await page.getByRole("button", { name: "Restore account" }).click();
  // "Return to sign-in" stands on the form too: only the form going away says that it worked.
  await expect(page.getByLabel("New password", { exact: true })).toHaveCount(0, { timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Return to sign-in" }).first()).toBeVisible();
  expect((await signIn(request, person.account)).ok(), "the old password stays dead").toBe(false);
  expect((await signIn(request, person.account, NEW_PASSWORD)).ok()).toBe(true);
  expect((await staff.membershipOf(person.account)).status, "the membership is not given back").toBe("revoked");

  await page.goto("/about");
  await page.goto(link);
  await page.getByLabel("New password", { exact: true }).fill(`${NEW_PASSWORD}2`);
  await page.getByRole("button", { name: "Restore account" }).click();
  await expectPlainWords(alerts(page).first());
  await page.context().close();
});

test("the 'not me' link of a security mail signs everybody out and works once", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "Alarmed");
  const inside = await memberPage(browser, person, "account?section=security", DESK);
  const mail = watchConsoleMail(person.account.email, "Your Space Works password was changed");
  const thief = await memberApi(request, person.account, staff.makerspaceId);
  await thief.post("/auth/change-password", { current_password: person.account.password, new_password: NEW_PASSWORD });
  const link = await mail.link("/security/not-me");
  const reset = watchConsoleMail(person.account.email, "Your password reset code");
  const page = await newPerson(browser, PHONE);
  await page.goto(link);
  await expect(page.getByRole("heading", { name: "Didn't do this?" })).toBeVisible({ timeout: 15_000 });
  expect((await signIn(request, person.account, NEW_PASSWORD)).ok(), "opening the link alone changes nothing").toBe(true);
  await page.getByRole("button", { name: "Secure my account" }).click();
  await expect(page.getByRole("heading", { name: "Your account is secured" })).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(page);
  expect((await signIn(request, person.account, NEW_PASSWORD)).ok(), "the thief's password is off").toBe(false);
  expect((await thief.call("GET", "/auth/me", undefined, false)).status).toBe(401);
  await inside.reload();
  await expect(inside.getByLabel("Password", { exact: true })).toBeVisible({ timeout: 20_000 });
  expect(await reset.code().catch(() => mailTexts(person.account.email, "Your password reset code", new Date(Date.now() - 120_000)).at(-1)?.match(/\b(\d{6})\b/)?.[1])).toMatch(/^\d{6}$/);

  await page.goto("/about");
  await page.goto(link);
  await page.getByRole("button", { name: "Secure my account" }).click();
  await expectPlainWords(alerts(page).first());
  await page.context().close();
  await inside.context().close();
});

test("no other sign-in is linked by default, and one the platform switches off leaves the page", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "One way in");
  const page = await memberPage(browser, person, "account?section=security", PHONE);
  await page.getByRole("link", { name: "Manage two-step sign-in" }).click();
  await expect(ownText(page, "No sign-in accounts are linked.")).toBeVisible({ timeout: 15_000 });
  const platform = await platformApi(request);
  const before = await platform.get<{ passkeys_enabled: boolean }>("/admin/platform/login-methods");
  const visitor = await newPerson(browser, PHONE);
  const passkey = visitor.getByRole("button", { name: "Sign in with a passkey" });
  const open = async () => { await visitor.goto(space("member")); await expect(visitor.getByLabel("Password", { exact: true })).toBeVisible({ timeout: 15_000 }); };
  try {
    await platform.patch("/admin/platform/login-methods", { passkeys_enabled: true });
    await open();
    await expect(passkey).toBeVisible();
    await platform.patch("/admin/platform/login-methods", { passkeys_enabled: false });
    await open();
    await expect(passkey).toHaveCount(0);
  } finally { await platform.patch("/admin/platform/login-methods", { passkeys_enabled: before.passkeys_enabled }); }
  const refused = await (await memberApi(request, person.account, staff.makerspaceId)).call("PATCH", "/admin/platform/login-methods", { passkeys_enabled: false }, false);
  expect(refused.status).toBe(403);
  await visitor.context().close();
  await page.context().close();
});
