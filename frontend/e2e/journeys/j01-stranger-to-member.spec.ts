import { expect, test, type Page } from "@playwright/test";

import { API_URL, SEED } from "../helpers";
import { StaffApi, escapeRegExp, memberApi, rowsOf, staffConsole, submitSignIn, unique, type Account } from "../r2";
import { watchConsoleMail } from "../consoleMail";
import {
  DESK, PHONE, THROWAWAY_PASSWORD, auditRows, expectNoSideScroll, expectOff, expectPlainWords, newPerson, space,
  withJoining, withModuleOff, wrongCode,
} from "./support-a";

// J01: a stranger makes an account, proves the email address, asks to join, and staff let them in. No other spec
// types the emailed sign-up code, sends the join form or approves the request on screen.

type RequestRow = { id: number; state: string; user: { id: number; email: string } | null };

async function openRequests(staff: StaffApi, email: string): Promise<RequestRow[]> {
  const rows = rowsOf(await staff.get<RequestRow[] | { results: RequestRow[] }>(
    `/admin/membership-requests?makerspace_id=${staff.makerspaceId}&q=${encodeURIComponent(email)}`));
  return rows.filter((row) => row.user?.email === email);
}

async function createAccountOnScreen(page: Page, account: Account, name: string) {
  await page.getByRole("radiogroup", { name: "Account access" }).getByRole("radio", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Create a member account" })).toBeVisible();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Email", { exact: true }).fill(account.email);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByLabel("Username", { exact: true }).fill(account.username);
  await expect(page.getByText("That username is free.")).toBeVisible();
  await page.getByRole("button", { name: "Create account", exact: true }).click();
}

test("a stranger creates an account, proves the email, asks to join, is declined once, then becomes a member", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.enableFeatures("membership.public_plans");
  const plan = await staff.post<{ id: number; name: string }>(`/admin/makerspaces/${staff.makerspaceId}/membership-plans`, {
    name: unique("Journey plan"), interval: "monthly", amount: "0.00", currency: "usd", is_public: true,
  });
  const username = unique("j01").toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, email: `${username}@e2e.local`, password: THROWAWAY_PASSWORD };
  const name = `Robin ${username}`;

  await withJoining(staff, { join_mode: "approval", payment_timing: "after_activation", joining_fee: "0", application_schema: null, join_order: "form_first" }, async () => {
    const page = await newPerson(browser, PHONE);
    const desk = await newPerson(browser, DESK);
    try {
      await page.goto(space("member"));
      await expect(page.getByRole("heading", { name: "Join this makerspace" }).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("radio", { name: new RegExp(escapeRegExp(plan.name)) })).toBeVisible();
      await expectNoSideScroll(page);
      await page.getByRole("button", { name: "Sign in to join" }).first().click();

      const mail = watchConsoleMail(account.email, "Verify your email");
      await createAccountOnScreen(page, account, name);
      await expect(page.getByText("We sent a 6-digit code to your email. Sign in, then type the code.")).toBeVisible();
      const code = await mail.code();
      await submitSignIn(page, account);
      await expect(page.getByRole("heading", { name: "Verify your email" })).toBeVisible({ timeout: 20_000 });

      // A wrong code is refused and the person stays on the step.
      await page.getByLabel("Verification code").fill(wrongCode(code));
      await page.getByRole("button", { name: "Verify email" }).click();
      await expect(page.getByRole("alert").filter({ hasText: "Invalid or expired verification code." })).toBeVisible();
      await expect(page.getByLabel("Verification code")).toBeVisible();
      await page.getByLabel("Verification code").fill(code);
      await page.getByRole("button", { name: "Verify email" }).click();

      const askToJoin = async () => {
        await page.getByRole("radio", { name: new RegExp(escapeRegExp(plan.name)) }).check();
        await page.getByRole("button", { name: "Request to join" }).click();
        await expect(page.getByRole("heading", { name: "Membership request sent" })).toBeVisible({ timeout: 15_000 });
      };
      await askToJoin();
      const member = await memberApi(request, account);
      const [first] = await openRequests(staff, account.email);
      expect(first).toMatchObject({ state: "requested" });

      // Staff say no first, with a reason; the applicant sees that it is over and may ask again.
      await staffConsole(desk, `members?section=requests&requestQ=${encodeURIComponent(account.email)}`);
      const requests = desk.getByRole("main");
      await expect(requests.getByText("Approve as Member")).toBeVisible();
      await expect(requests.getByText(name).first()).toBeVisible();
      await requests.getByRole("button", { name: "Decline", exact: true }).click();
      const reason = desk.getByRole("dialog", { name: "Decline membership request" });
      await expect(reason.getByRole("button", { name: "Confirm decision" })).toBeDisabled();
      await reason.getByLabel("Decision reason").fill("Please visit the open evening first.");
      await reason.getByRole("button", { name: "Confirm decision" }).click();
      await expect(reason).toBeHidden();
      await page.reload();
      await expect(page.getByRole("heading", { name: "Membership application: Declined" })).toBeVisible({ timeout: 15_000 });
      expect(await auditRows(staff, "membership.revoked", first.id)).toHaveLength(1);

      await askToJoin();
      await desk.reload();
      await requests.getByRole("button", { name: "Approve", exact: true }).click();
      await expect(requests.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0, { timeout: 15_000 });

      await page.goto(space("member"));
      await expect(page.getByRole("heading", { name: "Your membership" }).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { name: "Join this makerspace" })).toHaveCount(0);
      await expectNoSideScroll(page);

      const access = await member.get<{ memberships: { makerspace: { slug: string }; membership_status: string }[] }>("/memberships/me");
      expect(access.memberships.filter((row) => row.makerspace.slug === SEED.slug)).toMatchObject([{ membership_status: "active" }]);
      const rows = await openRequests(staff, account.email);
      expect(rows.filter((row) => row.state === "active"), "one approved request").toHaveLength(1);
      expect(rows.filter((row) => row.state === "requested"), "nothing left waiting").toHaveLength(0);
      const membership = await staff.membershipOf(account);
      expect(membership.status).toBe("active");
    } finally {
      await staff.post(`/admin/membership-plans/${plan.id}/archive`);
      await page.context().close();
      await desk.context().close();
    }
  });
});

test("signing up twice with one address says the same thing and does not take the account over", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const username = unique("j01twice").toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, email: `${username}@e2e.local`, password: THROWAWAY_PASSWORD };
  const page = await newPerson(browser, PHONE);
  try {
    const notices: string[] = [];
    for (const attempt of [account, { ...account, username: `${username}b`, password: `${THROWAWAY_PASSWORD}-other` }]) {
      await page.goto(`${space("member")}?mode=signup`);
      await createAccountOnScreen(page, attempt, "Robin Twice");
      const notice = page.getByText("We sent a 6-digit code to your email. Sign in, then type the code.");
      await expect(notice).toBeVisible();
      notices.push(await page.getByRole("main").getByRole("status").allInnerTexts().then((rows) => rows.join(" ").trim()));
      await expect(page.getByRole("alert")).toHaveCount(0);
    }
    expect(notices[1], "the second answer must not reveal that the address is taken").toBe(notices[0]);
    const login = (password: string) => request.post(`${API_URL}/api/v1/auth/login`, { data: { username: account.email, password } });
    expect((await login(`${THROWAWAY_PASSWORD}-other`)).ok(), "the second password must not work").toBe(false);
    expect((await login(account.password)).ok(), "the first password still works").toBe(true);
  } finally { await page.context().close(); }
});

test("a space that is closed, or by invitation only, says so and offers no form", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  const page = await newPerson(browser, PHONE);
  try {
    for (const [join_mode, heading, words] of [
      ["closed", "Membership applications are closed", "This makerspace is not accepting new members."],
      ["invite_only", "Invite-only makerspace", "Ask a space manager for an invitation."],
    ]) {
      await withJoining(staff, { join_mode }, async () => {
        await page.goto(space("member"));
        await expect(page.getByRole("heading", { name: heading })).toBeVisible({ timeout: 15_000 });
        await expect(page.getByText(words)).toBeVisible();
        await expect(page.getByRole("button", { name: /^(Request to join|Join instantly|Sign in to join)$/ })).toHaveCount(0);
      });
    }
  } finally { await page.context().close(); }
});

test("membership off removes joining and the request list; member accounts off removes sign-up but staff still sign in", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await withModuleOff(staff, "membership", async () => {
    await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/membership-plans`);
    const visitor = await newPerson(browser, PHONE);
    const desk = await newPerson(browser, DESK);
    try {
      await visitor.goto(space("member"));
      await expect(visitor.getByRole("main")).toBeVisible();
      await expect(visitor.getByRole("button", { name: /^Sign in/ }).first()).toBeVisible({ timeout: 15_000 });
      await expect(visitor.getByRole("group", { name: "Choose a plan" })).toHaveCount(0);
      await expect(visitor.getByRole("button", { name: "Request to join" })).toHaveCount(0);
      await staffConsole(desk, "members?section=requests");
      await expect(desk.getByRole("heading", { name: "Membership requests" })).toHaveCount(0);
    } finally { await visitor.context().close(); await desk.context().close(); }
  });

  await withModuleOff(staff, "member_accounts", async () => {
    const visitor = await newPerson(browser, PHONE);
    const desk = await newPerson(browser, DESK);
    try {
      await visitor.goto(`${space("member")}?mode=signup`);
      await expect(visitor.getByRole("main")).toBeVisible();
      await expect(visitor.getByText("Create account", { exact: true })).toHaveCount(0);
      await expect(visitor.getByRole("heading", { name: "Join this makerspace" })).toHaveCount(0);
      await staffConsole(desk);
      await expect(desk.getByRole("navigation").first()).toBeVisible();
    } finally { await visitor.context().close(); await desk.context().close(); }
  });
});

test("too short a password is refused in plain words before anything is sent", async ({ browser }) => {
  const page = await newPerson(browser, PHONE);
  try {
    const username = unique("j01weak").toLowerCase().replace(/[^a-z0-9]/g, "");
    await page.goto(`${space("member")}?mode=signup`);
    await createAccountOnScreen(page, { username, email: `${username}@e2e.local`, password: "password" }, "Robin Weak");
    await expectPlainWords(page.getByRole("alert").first());
    await expect(page.getByLabel("Email", { exact: true })).toHaveValue(`${username}@e2e.local`);
  } finally { await page.context().close(); }
});
