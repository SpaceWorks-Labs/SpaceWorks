import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { API_URL } from "../helpers";
import { StaffApi, memberApi, memberArea, submitSignIn, unique, type Account } from "../r2";
import { watchConsoleMail } from "../consoleMail";
import { DESK, PHONE, expectNoSideScroll, expectPlainWords, newMember, newPerson, space, wrongCode } from "./support-a";

// J02: a forgotten password, from the sign-in form to signing in with the new one. auth.spec and r3-ux-a-sign-in stop
// at the first recovery screen; nothing else types the emailed code or proves that the old sessions end.

const SUBJECT = "Your password reset code";
const NEW_PASSWORD = "Journey-Silver-Teapot-86!";

async function askForCode(page: Page, email: string) {
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByRole("button", { name: "Request recovery code" }).click();
  await expect(page.getByRole("heading", { name: "Enter your recovery code" })).toBeVisible({ timeout: 15_000 });
}

async function setPassword(page: Page, code: string, password: string) {
  await page.getByLabel("Six-digit code").fill(code);
  await page.getByLabel("New password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Update password" }).click();
}

const login = (request: APIRequestContext, account: Account) =>
  request.post(`${API_URL}/api/v1/auth/login`, { data: { username: account.username, password: account.password } });

test("a member resets a forgotten password and every old sign-in ends", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  const { account } = await newMember(staff, "Forgetful");
  const renewed = { ...account, password: NEW_PASSWORD };
  const other = await newPerson(browser, DESK);
  const page = await newPerson(browser, PHONE);
  try {
    // Two sessions are open before anything is forgotten: a browser and an API client.
    await memberArea(other, "", account);
    const session = await memberApi(request, account);

    await page.goto(space("member"));
    await page.getByRole("button", { name: /^Sign in to (join|your account)$/ }).first().click();
    await page.getByRole("link", { name: "Forgot password?" }).click();
    await expect(page.getByRole("heading", { name: "Reset password" })).toBeVisible();
    await expectNoSideScroll(page);
    const mail = watchConsoleMail(account.email, SUBJECT);
    await askForCode(page, account.email);
    const update = page.getByRole("button", { name: "Update password" });
    await expect(update).toBeDisabled();
    const code = await mail.code();

    await setPassword(page, wrongCode(code), NEW_PASSWORD);
    await expect(page.getByRole("alert").filter({ hasText: "Invalid or expired verification code." })).toBeVisible();
    await expect(page.getByLabel("Six-digit code")).toBeVisible();

    // Too weak a password is refused in plain words, and the same code still works afterwards.
    await setPassword(page, code, "password");
    await expectPlainWords(page.getByRole("alert").first());
    await expect(page.getByRole("heading", { name: "Password updated" })).toHaveCount(0);

    await setPassword(page, code, NEW_PASSWORD);
    await expect(page.getByRole("heading", { name: "Password updated" })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(page);

    // The other browser is signed out, and so is the API client.
    await other.goto(space("member"));
    await expect(other.getByRole("button", { name: /^Sign in to (join|your account)$/ }).first()).toBeVisible({ timeout: 20_000 });
    expect((await session.call("GET", "/memberships/me", undefined, false)).status, "the old session").toBe(401);

    expect((await login(request, account)).ok(), "the old password").toBe(false);
    await page.getByRole("link", { name: "Go to sign in" }).click();
    const opener = page.getByRole("button", { name: /^Sign in to (join|your account)$/ }).first();
    await expect(opener.or(page.getByLabel("Email", { exact: true })).first()).toBeVisible({ timeout: 15_000 });
    if (await opener.isVisible()) await opener.click();
    await submitSignIn(page, renewed);
    await expect(page.getByRole("button", { name: new RegExp(account.username) }).first()).toBeVisible({ timeout: 20_000 });

    // One code, one use.
    const again = await request.post(`${API_URL}/api/v1/auth/reset-password`, {
      data: { email: account.email, code, new_password: `${NEW_PASSWORD}-again` },
    });
    expect(again.status(), "the used code").toBe(400);
    expect((await login(request, { ...account, password: `${NEW_PASSWORD}-again` })).ok()).toBe(false);
  } finally {
    await page.context().close();
    await other.context().close();
  }
});

test("an unknown address gets the same answer, and asking again has to wait", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  const { account } = await newMember(staff, "Known");
  const page = await newPerson(browser, PHONE);
  try {
    const answers: string[] = [];
    for (const email of [account.email, `${unique("nobody").replace(/\W/g, "")}@e2e.local`]) {
      await page.goto("/reset-password");
      await askForCode(page, email);
      await expect(page.getByRole("alert")).toHaveCount(0);
      answers.push((await page.getByRole("main").innerText()).replaceAll(email, "<email>").replace(/\d+s\b/g, "Ns"));
      await expect(page.getByRole("button", { name: /^Request another code in \d+s$/ })).toBeDisabled();
    }
    expect(answers[1], "the answer must not reveal whether an account exists").toBe(answers[0]);
  } finally { await page.context().close(); }
});
