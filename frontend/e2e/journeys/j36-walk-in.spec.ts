import { expect, test, type Locator } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { EVIDENCE_FIXTURE, ownText } from "../helpers";
import { StaffApi, escapeRegExp, memberArea, rowsOf, staffConsole, unique, type Account } from "../r2";
import {
  DESK, PHONE, THROWAWAY_PASSWORD, expectAudit, newPerson, newProduct, space, withFeaturesOff, withJoining,
} from "./support-a";

// J36: a walk-in without an account. The desk records them and lends to them; they switch on loan mail from the
// message it sends; later the desk mails them a link that makes the same record their own account. A second walk-in,
// a guest-pass holder who never gets an account, has their data erased on a request the desk records and approves.

const JOINING = { join_mode: "open", payment_timing: "after_activation", joining_fee: "0", application_schema: null, default_plan: null };

async function pick(scope: Locator, label: string, text: string) {
  await scope.getByRole("combobox", { name: label }).fill(text);
  await scope.getByRole("option", { name: new RegExp(escapeRegExp(text)) }).first().click();
}

const spaceName = async (staff: StaffApi) => (await staff.get<{ name: string }>(`/admin/makerspaces/${staff.makerspaceId}`)).name;

test("a walk-in borrows, switches on loan mail, and makes the desk record their own account", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership", "email");
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout");
  const item = await newProduct(staff, "Walk-in sander", 3, { public_self_checkout_enabled: true });
  const visitor = unique("Nadia Walkin");
  const email = `${visitor.toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local`;
  const name = await spaceName(staff);
  const desk = await newPerson(browser, DESK);
  const guest = await newPerson(browser, PHONE);
  try {
    // With guest passes on, the desk would register a guest instead of a member.
    await withFeaturesOff(staff, ["membership.guest_passes"], () => withJoining(staff, JOINING, async () => {
      await staffConsole(desk, "direct");
      await desk.getByRole("button", { name: "New handout" }).first().click();
      const dialog = desk.getByRole("dialog", { name: "Guided direct handout" });
      const compact = dialog.getByRole("button", { name: "Compact view" });
      await expect(compact.or(dialog.getByRole("button", { name: "Guided view" }))).toBeVisible();
      if (await compact.isVisible()) await compact.click();

      await dialog.getByRole("button", { name: "Not a member yet? Add a walk-in" }).click();
      await dialog.getByLabel("Name", { exact: true }).fill(visitor);
      await dialog.getByLabel(/^Email/).fill(email);
      const contactMail = watchConsoleMail(email, `Confirm this address to get loan reminders from ${name}`);
      const made = desk.waitForResponse((response) => response.url().endsWith("/walk-in-members") && response.request().method() === "POST");
      await dialog.getByRole("button", { name: "Add walk-in", exact: true }).click();
      const walkIn = await (await made).json() as { user_id: number; username: string };
      const waiver = dialog.getByRole("button", { name: "Record witnessed waiver acceptance" });
      const accepted = dialog.getByText("This member has accepted the current waiver.");
      await expect(waiver.or(accepted).first()).toBeVisible({ timeout: 15_000 });
      if (await waiver.isVisible()) {
        await waiver.click();
        await desk.getByRole("dialog", { name: new RegExp(`^Did ${escapeRegExp(visitor)} accept`) }).getByRole("button", { name: "Record acceptance" }).click();
        await expect(accepted).toBeVisible({ timeout: 15_000 });
      }
      await dialog.getByRole("button", { name: "Add item" }).click();
      await pick(dialog, "Product", item.name);
      await dialog.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
      await expect(ownText(dialog, "Photo uploaded")).toBeVisible({ timeout: 20_000 });
      await dialog.getByRole("button", { name: "Issue direct handout" }).click();
      await expect(ownText(desk, new RegExp(`^Handout #\\d+ recorded for ${escapeRegExp(visitor)}`))).toBeVisible({ timeout: 20_000 });

      await test.step("the loan mail link switches reminders on and signs nobody in", async () => {
        await guest.goto(await contactMail.link("/confirm-contact"));
        await guest.getByRole("button", { name: "Confirm this address" }).click();
        await expect(guest.getByRole("heading", { name: "Loan reminders are on" })).toBeVisible({ timeout: 15_000 });
        await expectAudit(staff, "member.walk_in_contact_confirmed", walkIn.user_id);
      });

      const account: Account = { username: walkIn.username, email, password: THROWAWAY_PASSWORD };
      await test.step("the desk mails the account link and the walk-in chooses a password", async () => {
        const accountMail = watchConsoleMail(email, `Your account at ${name}`);
        await staffConsole(desk, `members?q=${encodeURIComponent(visitor)}`);
        await desk.getByRole("button", { name: /^Actions for / }).first().click();
        await desk.getByRole("menuitem", { name: /^Member details…?$/ }).click();
        await desk.getByRole("button", { name: "Send account link" }).click();
        await expect(ownText(desk, `Link sent to ${email}. It works once, for 72 hours.`)).toBeVisible({ timeout: 15_000 });
        await expectAudit(staff, "member.walk_in_account_link_sent", walkIn.user_id);
        await guest.goto(await accountMail.link("/reset-password"));
        await guest.getByLabel("New password", { exact: true }).fill(account.password);
        await guest.getByLabel("Confirm password", { exact: true }).fill(account.password);
        await guest.getByRole("button", { name: "Make my account" }).click();
        await expect(guest.getByRole("heading", { name: "Your account is ready" })).toBeVisible({ timeout: 15_000 });
      });

      await test.step("the loan from the desk is in their account", async () => {
        await memberArea(guest, "loans", account);
        const loans = guest.getByRole("main").getByRole("region", { name: "Active loans" });
        await expect(loans).toContainText(item.name, { timeout: 15_000 });
      });
    }));
  } finally {
    await desk.context().close();
    await guest.context().close();
  }
});

type Erasure = { id: number; member_name: string; member_note: string; status: string };

test("the desk records and approves the erasure of a guest who has no account", async ({ page, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  const before = await staff.features();
  await staff.enableFeatures("membership.guest_passes", "membership.erasure", "membership.records");
  try {
    const base = `/admin/makerspaces/${staff.makerspaceId}`;
    const visitor = unique("Gita Guest");
    const email = `${visitor.toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local`;
    const made = await staff.post<{ user_id: number; guest_pass_id?: number }>(`${base}/walk-in-members`, { display_name: visitor, email });
    expect(made.guest_pass_id, "walk-ins are registered on a guest pass while the space's policy is its default").toBeTruthy();
    const reason = unique("Asked at the desk");

    await page.setViewportSize(DESK);
    await staffConsole(page, "members?section=guests");
    await page.getByRole("searchbox", { name: "Guest or sponsor" }).or(page.getByLabel("Guest or sponsor")).first().fill(visitor);
    await page.getByRole("button", { name: `Data requests of ${visitor}` }).click();
    await page.getByRole("button", { name: "Record an erasure request" }).click();
    const ask = page.getByRole("dialog", { name: "Record an erasure request" });
    await ask.getByLabel("How and when did they ask?").fill(reason);
    await ask.getByRole("button", { name: "Record request", exact: true }).click();
    await expect(ownText(page, "Erasure request recorded. Decide it in Members › Titles and links.")).toBeVisible({ timeout: 15_000 });

    const queue = `${base}/erasure-requests`;
    const asked = rowsOf(await staff.get<{ results: Erasure[] }>(`${queue}?status=requested`)).find((row) => row.member_note === reason);
    expect(asked, "the recorded request is waiting").toBeTruthy();

    await page.goto(space("admin/members?section=tools"));
    const row = page.locator("div").filter({ hasText: reason }).filter({ has: page.getByRole("button", { name: "Approve", exact: true }) }).last();
    await row.getByRole("button", { name: "Approve", exact: true }).click();
    const sure = page.getByRole("dialog", { name: "Approve erasure request" });
    await expect(sure).toContainText("This cannot be undone.");
    await sure.getByRole("button", { name: "Approve and erase" }).click();
    await expect(sure).toBeHidden({ timeout: 15_000 });
    await expectAudit(staff, "membership.erasure_approved", asked!.id);

    const passes = rowsOf(await staff.get<{ results: { id: number; holder_email: string; status: string }[] }>(
      `${base}/guest-passes?${new URLSearchParams({ q: visitor })}`));
    expect(passes.filter((pass) => pass.holder_email === email), "the roster no longer shows who the guest was").toEqual([]);
  } finally {
    const now = await staff.features();
    await staff.setFeatures(before, now.filter((key) => !before.includes(key)));
  }
});
