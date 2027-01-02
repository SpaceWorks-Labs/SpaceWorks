import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { SEED, ownText, alerts } from "../helpers";
import { StaffApi, submitSignIn, unique, type Account } from "../r2";
import { watchConsoleMail } from "../consoleMail";
import {
  DESK, PHONE, THROWAWAY_PASSWORD, allRows, authenticatorCode, enrolAuthenticator, expectAudit, expectNoSideScroll,
  expectStaffPageGone, newMember, newPerson, newStaff, platformApi, signInToSecondStep, space, withFeaturesOff, wrongCode,
} from "./support-a";

// J03: a Space Manager invites somebody who has no account yet; they make one, prove the invited address, become
// staff, and set up two-step sign-in with an authenticator. r3-edit-staff reads refusals through the API and
// r3-ux-b-staff-roles looks at the screen; neither types an invitation code or an authenticator code in the browser.
// Built-in roles replaced custom roles (apps/makerspaces/role_catalog.py), so the second person gets "Handover".

type StaffRow = { id: number; username: string; roles: string[]; status: string };
type Invitation = { id: number; email: string; accepted_at: string | null };

const staffRoles = (staff: StaffApi) => `/admin/makerspaces/${staff.makerspaceId}/staff-roles/`;

/** Granting roles needs a manager with a second step, so this one has an authenticator from the start. */
async function managerDesk(page: Page, request: APIRequestContext, staff: StaffApi) {
  const manager = await newStaff(request, staff, "Keeper", "space_manager");
  const secret = await enrolAuthenticator(request, manager.account);
  await signInToSecondStep(page, space("admin/users"), manager.account);
  await page.getByLabel("Authenticator code").fill(authenticatorCode(secret));
  await page.getByRole("button", { name: "Verify", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Staff & roles" })).toBeVisible({ timeout: 20_000 });
  return { manager, secret };
}

async function createInvitedAccount(page: Page, account: Account) {
  await page.getByRole("radiogroup", { name: "Account access" }).getByRole("radio", { name: "Create account" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Sam Starter");
  await page.getByLabel("Email", { exact: true }).fill(account.email);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByLabel("Username", { exact: true }).fill(account.username);
  await expect(ownText(page, "That username is free.")).toBeVisible();
  const mail = watchConsoleMail(account.email, "Verify your email");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(ownText(page, "We sent a 6-digit code to your email. Sign in, then type the code.")).toBeVisible();
  const code = await mail.code();
  await submitSignIn(page, account);
  await page.getByLabel("Verification code").fill(code);
  await page.getByRole("button", { name: "Verify email" }).click();
}

test("an invited person makes an account, joins the team, and signs in with an authenticator and once with a recovery code", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("staff.invitations");
  const username = unique("j03").toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, email: `${username}@e2e.local`, password: THROWAWAY_PASSWORD };
  const desk = await newPerson(browser, DESK);
  const page = await newPerson(browser, PHONE);
  const stranger = await newPerson(browser, PHONE);
  try {
    const { manager } = await managerDesk(desk, request, staff);
    const mail = watchConsoleMail(account.email, `Staff invitation to ${SEED.makerspaceName}`);
    await desk.getByRole("button", { name: "Add staff", exact: true }).click();
    const invite = desk.getByRole("dialog", { name: "Add staff" });
    await invite.getByRole("radio", { name: "Invite by email" }).click();
    await invite.getByLabel("Email", { exact: true }).fill(account.email);
    await expect(invite.getByRole("checkbox", { name: "Space Manager", exact: true }), "only the platform grants this role").toHaveCount(0);
    await invite.getByRole("checkbox", { name: "Inventory Manager", exact: true }).check();
    await invite.getByRole("button", { name: "Send invitation" }).click();
    await expect(invite).toBeHidden({ timeout: 15_000 });
    const link = await mail.link("/staff-invitations/accept");

    // Somebody else who opens the link is told whose it is and gets no role.
    const other = await newMember(staff, "Passerby");
    await stranger.goto(link);
    await submitSignIn(stranger, other.account);
    await expect(stranger.getByRole("heading", { name: "Accept your staff invitation" })).toBeVisible({ timeout: 20_000 });
    await stranger.getByRole("button", { name: "Email me a code" }).click();
    await expect(stranger.getByRole("alert").filter({ hasText: "This invitation was sent to a different email address." })).toBeVisible();

    await page.goto(link);
    await createInvitedAccount(page, account);
    await expect(page.getByRole("heading", { name: "Accept your staff invitation" })).toBeVisible({ timeout: 20_000 });
    const proof = watchConsoleMail(account.email, `Your code to accept a staff role at ${SEED.makerspaceName}`);
    await page.getByRole("button", { name: "Email me a code" }).click();
    const code = await proof.code();
    await page.getByLabel("6-digit code").fill(wrongCode(code));
    await page.getByRole("button", { name: "Accept invitation" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "That code is not right or has expired." })).toBeVisible();
    await page.getByLabel("6-digit code").fill(code);
    await page.getByRole("button", { name: "Accept invitation" }).click();
    await expect(page.getByRole("heading", { name: "You're on the team" })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(page);

    // The console holds inventory work only. Staff and settings explain themselves instead of breaking.
    await page.getByRole("link", { name: "Open the staff console" }).click();
    await expect(page.getByText("Set up two-step sign-in", { exact: true }).first()).toBeVisible({ timeout: 20_000 });
    await page.goto(space("admin/inventory"));
    await expect(page.getByRole("heading", { name: "Inventory", level: 1 })).toBeVisible({ timeout: 15_000 });
    await expectStaffPageGone(page, "users");
    await expectStaffPageGone(page, "settings");

    // Two-step sign-in, typed the way a phone app shows it.
    await page.goto("/mfa");
    await page.getByLabel("Confirm your current password").fill(account.password);
    await page.getByRole("button", { name: "Enroll authenticator" }).click();
    await page.getByRole("button", { name: "Show enrollment QR and key" }).click();
    await expect(page.getByRole("img", { name: "Scan to add SpaceWorks to your authenticator" })).toBeVisible();
    await ownText(page, "Can't scan? Enter this key").click();
    const secret = (await page.getByRole("group").filter({ hasText: "Can't scan? Enter this key" }).getByRole("paragraph").innerText()).trim();
    await page.getByLabel("Authenticator code").fill(wrongCode(authenticatorCode(secret)));
    await page.getByRole("button", { name: "Verify", exact: true }).click();
    await expect(alerts(page).first()).toBeVisible();
    await page.getByLabel("Authenticator code").fill(authenticatorCode(secret, -1));
    await page.getByRole("button", { name: "Verify", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Save your recovery codes" })).toBeVisible({ timeout: 15_000 });
    const recovery = await page.getByRole("list").filter({ has: page.getByRole("listitem") }).first().getByRole("listitem").allInnerTexts();
    expect(recovery.length).toBeGreaterThanOrEqual(8);
    await page.getByRole("button", { name: "I saved my codes. Continue" }).click();
    await expect(ownText(page, "Authenticator on")).toBeVisible({ timeout: 15_000 });

    // Every later sign-in asks. The authenticator works; a recovery code works exactly once.
    const signIn = async (type: "totp" | "recovery", value: string, works: boolean) => {
      const later = await newPerson(browser, DESK);
      try {
        await signInToSecondStep(later, space("admin/inventory"), account);
        if (type === "recovery") {
          await later.getByRole("button", { name: "Use a recovery code instead" }).click();
          await later.getByLabel("Recovery code").fill(value);
        } else await later.getByLabel("Authenticator code").fill(value);
        await later.getByRole("button", { name: "Verify", exact: true }).click();
        if (works) await expect(later.getByRole("heading", { name: "Inventory", level: 1 })).toBeVisible({ timeout: 20_000 });
        else await expect(alerts(later).first()).toBeVisible();
      } finally { await later.context().close(); }
    };
    await signIn("totp", authenticatorCode(secret), true);
    await signIn("recovery", recovery[0].trim(), true);
    await signIn("recovery", recovery[0].trim(), false);

    // Accepting again changes nothing, and the grant is on the record once, in the right space.
    const platform = await platformApi(request);
    const invitations = await allRows<Invitation>(platform, `/admin/makerspaces/${staff.makerspaceId}/staff-invitations`);
    const invitation = invitations.find((row) => row.email === account.email);
    expect(invitation?.accepted_at).toBeTruthy();
    await expectAudit(platform, "staff_invitation.accepted", invitation!.id);
    const rows = await allRows<StaffRow>(platform, staffRoles(staff));
    expect(rows.filter((row) => row.username === username)).toMatchObject([{ roles: ["inventory_manager"], status: "active" }]);
    await page.goto(link);
    await expect(page.getByRole("button", { name: "Email me a code" }).or(page.getByLabel("Email", { exact: true })).first()).toBeVisible({ timeout: 15_000 });
    if (await page.getByRole("button", { name: "Email me a code" }).isVisible()) {
      await page.getByRole("button", { name: "Email me a code" }).click();
      await expect(alerts(page).first()).toBeVisible();
    }

    // The same manager gives an existing member the front desk.
    const helper = await newMember(staff, "Helper");
    await desk.getByRole("button", { name: "Add staff", exact: true }).click();
    const grant = desk.getByRole("dialog", { name: "Add staff" });
    await grant.getByRole("radio", { name: "A member of this space" }).click();
    await grant.getByLabel("Find a member").fill(helper.account.username);
    await grant.getByRole("group", { name: "Member", exact: true }).getByRole("radio").first().check();
    await grant.getByRole("checkbox", { name: "Handover", exact: true }).check();
    await grant.getByRole("button", { name: "Grant roles" }).click();
    await expect(ownText(desk, /^Staff roles granted to /)).toBeVisible({ timeout: 15_000 });
    await expectAudit(platform, "staff_role.granted", helper.userId, manager.userId);
  } finally {
    for (const open of [desk, page, stranger]) await open.context().close();
  }
});

test("after the grace the console leads to setting up two-step sign-in, and member pages keep working", async ({ page, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  const person = await newStaff(request, staff, "Lapsed", "inventory_manager");
  await enrolAuthenticator(request, person.account);
  // Resetting an authenticator ends the three-day grace at once (accounts/mfa_grace.py close_grace).
  const platform = await platformApi(request);
  const row = (await allRows<StaffRow>(platform, staffRoles(staff)))
    .find((entry) => entry.username === person.account.username);
  expect(row, "the granted staff row").toBeTruthy();
  await platform.post(`${staffRoles(staff)}${row!.id}/mfa-reset`, { reason: "Lost phone (browser journey)" });

  await page.setViewportSize(PHONE);
  await page.goto(space("admin/inventory"));
  await submitSignIn(page, person.account);
  await expect(page.getByRole("heading", { name: "Set up two-step sign-in" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole("link", { name: "Go to your member area" })).toBeVisible();
  await expectNoSideScroll(page);
  await page.getByRole("link", { name: "Set up two-step sign-in" }).click();
  await expect(page).toHaveURL(/\/mfa/);
  await expect(page.getByRole("button", { name: "Enroll authenticator" })).toBeVisible({ timeout: 15_000 });
  await page.goto(space("member"));
  // "Your makerspace access" is also the title while the page loads; this section is only there for a member let in.
  await expect(page.getByRole("heading", { name: "Your membership" }).first()).toBeVisible({ timeout: 15_000 });
});

test("with staff invitations off, only existing members can be added", async ({ page, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("staff.invitations");
  await withFeaturesOff(staff, ["staff.invitations"], async () => {
    await managerDesk(page, request, staff);
    await page.getByRole("button", { name: "Add staff", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Add staff" });
    await expect(dialog.getByLabel("Find a member")).toBeVisible();
    await expect(dialog.getByRole("radio", { name: "Invite by email" })).toHaveCount(0);
    await expect(page.getByRole("tab", { name: "Invitations", exact: true })).toHaveCount(0);
  });
});
