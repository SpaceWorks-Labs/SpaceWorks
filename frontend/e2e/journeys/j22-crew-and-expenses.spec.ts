import { expect, test, type Page } from "@playwright/test";

import { EVIDENCE_FIXTURE } from "../helpers";
import { MANAGER, StaffApi, isoIn, localInput, memberApi, publishedEvent, rowsOf, staffConsole, unique, registerByApi } from "../r2";
import { ensureRecentAuthentication } from "../ui-overlap/seedResources";
import { DESK, PHONE, expectNoSideScroll, expectOff, expectPlainWords, newMember, newPerson, withModuleOff } from "./support-a";
import { confirmIdentity, memberPage, space, waitUntilOver } from "./support-b";

// J22, helping at an event and getting the train fare back. Logging volunteer hours and staff approving one and
// rejecting another is r3-volunteer-hours.spec.ts.

type Versioned = { id: number; version: number };
type Pool = { pool: { version: number; total_minor: number; available_minor: number; reserved_minor: number; committed_minor: number } };
type Claim = { id: number; state: string; version: number; claimed_minor: number };

test.setTimeout(420_000);

test("the crew link: a member offers to help, staff approve, and a closed link explains itself", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.crew"]);
  const helper = await newMember(staff, "Helper");
  const event = await publishedEvent(staff, unique("Street workshop"));
  const phone = await memberPage(browser, helper, `events/${event.id}/crew`, PHONE);
  await expect(phone.getByText("This crew sign-up is not open.")).toBeVisible({ timeout: 15_000 });

  await page.setViewportSize(DESK);
  await staffConsole(page, `events?event=${event.id}&eventTab=crew`);
  const crew = page.getByRole("region", { name: "Crew", exact: true });
  await crew.getByLabel("Open the crew sign-up link").check();
  await crew.getByLabel("Review each sign-up before approving").check();
  await expect(crew.getByRole("link", { name: new RegExp(`/member/events/${event.id}/crew$`) })).toBeVisible();

  await phone.reload();
  await phone.getByLabel("How would you like to help? (optional)").fill("Door");
  await expectNoSideScroll(phone);
  await phone.getByRole("button", { name: "Sign up", exact: true }).click();
  await expect(phone.getByText("Waiting for review")).toBeVisible();

  await page.reload();
  const waiting = crew.getByRole("list", { name: "Waiting for review" }).getByRole("listitem").filter({ hasText: "Helper" });
  await expect(waiting).toContainText("Door", { timeout: 15_000 });
  await waiting.getByRole("button", { name: "Approve" }).click();
  await expect(crew.getByRole("list", { name: "On the crew" })).toContainText("Helper", { timeout: 15_000 });
  await phone.reload();
  await expect(phone.getByText("You are on the crew")).toBeVisible({ timeout: 15_000 });
  await phone.close();
});

/** A reimbursement programme with 100.00 to give, set up the way finance leaves it before the event. */
async function openProgramme(staff: StaffApi, admin: string) {
  await ensureRecentAuthentication(staff);
  const { body: made } = await staff.command<Versioned & { pool_id: number; pool_version: number }>(`${admin}/programme/`, 0, {
    currency: "USD", initial_total_minor: 10_000,
    initial_settings: { attendance_required: false, allowed_categories: ["rail"], claim_due_at: isoIn(168) },
  });
  await staff.command(`${admin}/programme/`, made.version, {
    policy_revision: 1, settings: { enabled: true }, pool_id: made.pool_id, expected_pool_version: made.pool_version,
    budget_delta_minor: 0, reason_code: "approved",
  }, "PATCH");
}

async function fillExpense(page: Page, position: number, amount: string) {
  const expense = page.getByRole("group", { name: "Expense", exact: true }).nth(position);
  const day = new Date(Date.now() - 86_400_000).toISOString().slice(0, 10);
  await expense.getByLabel("Vendor").fill("City Rail");
  await expense.getByLabel("Traveller").fill("Tilda Journey");
  await expense.getByLabel("Expense description").fill("Return ticket to the workshop");
  await expense.getByLabel("Expense date").fill(day);
  await expense.getByLabel(/^Original amount \(USD\)/).fill(amount);
  await expense.getByLabel("Travel mode").selectOption("rail");
  await expense.getByLabel("Origin").fill("Central station");
  await expense.getByLabel("Destination").fill("Workshop station");
  await expense.getByLabel(/^Receipt total \(USD\)/).fill(amount);
  await expense.getByLabel("Receipt files").setInputFiles(EVIDENCE_FIXTURE);
  await expect(expense.getByText("1 of 1 files attached.")).toBeVisible({ timeout: 45_000 });
}

test("travel support: asked for, awarded, claimed with a receipt, refused, appealed and put right", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership", "event_reimbursements");
  await staff.setFeatures(["finance.ledger"]);
  const traveller = await newMember(staff, "Tilda");
  const member = await memberApi(request, traveller.account);
  const endsAt = new Date(Date.now() + 150_000).toISOString();
  const event = await publishedEvent(staff, unique("Travel workshop"), {
    starts_at: isoIn(-1), ends_at: endsAt, registration_cutoff_lead_minutes: null,
  });
  await registerByApi(member, event);
  const admin = `/admin/events/${event.id}/reimbursements`;
  const own = `/member/makerspaces/${staff.makerspaceId}/events/${event.id}/reimbursement`;
  await openProgramme(staff, admin);
  const pool = async () => (await staff.get<Pool>(`${admin}/programme/`)).pool;
  const claims = async () => rowsOf(await staff.get<{ results: Claim[] }>(`${admin}/claims/`));

  const phone = await memberPage(browser, traveller, `events/${event.id}/reimbursement`, PHONE);
  await page.setViewportSize(DESK);
  await test.step("the member asks for 60.00", async () => {
    await phone.getByRole("link", { name: /^(Start|Continue) support request$/ }).click();
    const form = phone.getByRole("region", { name: "Travel support request" });
    await form.getByLabel(/Estimate Rail amount/).fill("60.00");
    await form.getByLabel("Travel mode").selectOption("rail");
    await form.getByLabel("Origin").fill("Central station");
    await form.getByLabel("Destination").fill("Workshop station");
    const need = form.getByLabel(/Need Statement/);
    if (await need.count()) await need.fill("I study and pay for the train myself.");
    const consent = form.getByRole("checkbox", { name: "I choose to submit this travel support request with these estimates and details." });
    await phone.getByRole("button", { name: "Submit support request" }).click();
    await expect(phone.getByText("Your request was submitted.")).toHaveCount(0);
    await consent.check();
    await expectNoSideScroll(phone);
    await phone.getByRole("button", { name: "Submit support request" }).click();
    await expect(phone.getByText("Your request was submitted.").first()).toBeVisible({ timeout: 15_000 });
  });

  await test.step("staff cannot offer more than the budget holds, then offer 50.00", async () => {
    await staffConsole(page, `events?event=${event.id}&eventTab=reimbursements`);
    await page.getByRole("button", { name: "Review request" }).click();
    const review = page.getByRole("dialog", { name: /^Review / });
    await expect(review).toContainText("Available: $100.00.");
    await review.getByLabel("Outcome").selectOption({ label: "Offer award" });
    await review.getByLabel("Accept by").fill(localInput(isoIn(48)));
    await review.getByLabel("Decision reason").selectOption({ label: "Based on need" });
    await review.getByLabel(/^Award cap \(USD\)/).fill("150.00");
    await review.getByRole("button", { name: "Confirm decision" }).click();
    await expectPlainWords(review.getByRole("alert"));
    expect((await pool()).reserved_minor).toBe(0);
    await review.getByLabel(/^Award cap \(USD\)/).fill("50.00");
    await review.getByRole("button", { name: "Confirm decision" }).click();
    await confirmIdentity(page, MANAGER, () => expect(review).toBeHidden({ timeout: 15_000 }));
    expect(await pool()).toMatchObject({ total_minor: 10_000, available_minor: 5_000, reserved_minor: 5_000 });
  });

  await test.step("the member accepts; a claim only opens when the event is over", async () => {
    await phone.goto(space(`member/events/${event.id}/reimbursement`));
    await phone.getByRole("button", { name: "Accept award" }).click();
    const sure = phone.getByRole("dialog", { name: "Accept this award?" });
    await sure.getByRole("button", { name: /Accept|Confirm/ }).click();
    await expect(phone.getByText(/Accepted · up to/)).toBeVisible({ timeout: 15_000 });
    await waitUntilOver(endsAt);
  });

  await test.step("the claim: a receipt, a draft, and it is sent once", async () => {
    await phone.goto(space(`member/events/${event.id}/reimbursement/claim`));
    await phone.getByRole("button", { name: "Start expense claim" }).click();
    await phone.getByRole("button", { name: "Add expense" }).click();
    await fillExpense(phone, 0, "48.50");
    await expect(phone.getByRole("button", { name: "Submit saved claim" })).toBeDisabled();
    await phone.getByRole("button", { name: "Save claim draft" }).click();
    await expect(phone.getByText("Your claim was saved.")).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(phone);

    await test.step("the same receipt cannot carry a second expense", async () => {
      await phone.getByRole("button", { name: "Add expense" }).click();
      await fillExpense(phone, 1, "48.50");
      await phone.getByRole("button", { name: "Save claim draft" }).click();
      if (!await phone.getByRole("alert").first().waitFor({ timeout: 10_000 }).then(() => true, () => false)) {
        await phone.getByRole("button", { name: "Submit saved claim" }).click();
      }
      await expectPlainWords(phone.getByRole("alert").first());
      expect((await claims()).every((row) => row.state !== "submitted")).toBe(true);
      await phone.reload();
      const expenses = phone.getByRole("group", { name: "Expense", exact: true });
      await expect(expenses.first()).toBeVisible({ timeout: 15_000 });
      if (await expenses.count() > 1) {
        await expenses.nth(1).getByRole("button", { name: "Remove expense" }).click();
        await phone.getByRole("button", { name: "Save claim draft" }).click();
        await expect(phone.getByText("Your claim was saved.")).toBeVisible({ timeout: 15_000 });
      }
    });
    await phone.getByRole("button", { name: "Submit saved claim" }).click();
    await expect(phone.getByText(/^Claim status: Submitted/)).toBeVisible({ timeout: 15_000 });
    expect((await claims()).map((row) => [row.state, row.claimed_minor])).toEqual([["submitted", 4_850]]);
    const stranger = await staff.call<{ asset_id?: number }>("GET", `${own}/claim/`, undefined, false);
    expect(stranger.status, "the member address never shows someone else's claim").not.toBe(200);
  });

  const claim = (await claims())[0];
  const decide = async (outcome: string, amount: string | undefined, reason: string, note: string, button: string) => {
    await staffConsole(page, `events?event=${event.id}&eventTab=reimbursements&support=claim&claim=${claim.id}`);
    await page.getByLabel("Outcome", { exact: true }).selectOption({ label: outcome });
    if (amount) await page.getByLabel(/^Approved amount for expense 1/).fill(amount);
    await page.getByLabel("Reason for expense 1").selectOption({ label: reason });
    await page.getByLabel("Decision reason").selectOption({ label: reason });
    await page.getByLabel("Decision note").fill(note);
    await page.getByRole("checkbox", { name: "I reviewed the expense allocations, eligibility evidence, cap and decision." }).check();
    await page.getByRole("button", { name: button }).click();
    await confirmIdentity(page, MANAGER, async () => undefined);
  };
  await test.step("finance refuses; the member appeals once; finance corrects the decision", async () => {
    await decide("Rejected", undefined, "Not enough evidence", "The receipt is not readable.", "Confirm finance decision");
    await expect.poll(async () => (await claims())[0].state).toBe("rejected");
    expect((await pool()).committed_minor).toBe(0);

    await phone.goto(space(`member/events/${event.id}/reimbursement`));
    await phone.getByRole("link", { name: "Appeal decision" }).or(phone.getByRole("button", { name: "Appeal decision" })).click();
    await phone.getByLabel("Appeal statement").fill("The receipt shows the date and the amount.");
    await phone.getByRole("button", { name: "Submit appeal" }).click();
    await expect(phone.getByText("Your appeal was submitted.").first()).toBeVisible({ timeout: 15_000 });

    await decide("Approved", "48.50", "Approved as claimed", "Read again: the receipt is clear.", "Append corrected decision");
    await expect.poll(async () => (await claims())[0].state).toBe("approved");
    const after = await pool();
    expect(after.available_minor + after.reserved_minor + after.committed_minor, "nothing is given out twice").toBeLessThanOrEqual(after.total_minor);
    await phone.goto(space(`member/events/${event.id}/reimbursement`));
    await expect(phone.getByText(/Approved \$48\.50 · paid \$0\.00/)).toBeVisible({ timeout: 15_000 });
    const again = await member.command(`${own}/claim/appeal/`, 0, { current_revision: 1, statement: "Once more." }, "POST", false);
    expect(again.status, "one appeal per claim").toBeGreaterThanOrEqual(400);
  });

  await test.step("the add-on off: the event stays, travel support goes; events off names what needs it", async () => {
    await withModuleOff(staff, "event_reimbursements", async () => {
      await expectOff(staff, `${admin}/claims/`);
      await phone.reload();
      await expect(phone.getByText(/Accepted · up to|Approved \$48\.50/)).toHaveCount(0);
      const visitor = await newPerson(browser, PHONE);
      await visitor.goto(space(`events/${event.public_token}`));
      await expect(visitor.getByRole("heading", { name: event.title }).first()).toBeVisible({ timeout: 15_000 });
      await visitor.close();
    });
    await page.goto(space("admin/modules"));
    await page.getByLabel("Search areas and features").fill("events");
    await page.getByRole("switch", { name: "Events", exact: true }).first().click();
    const warning = page.getByRole("dialog", { name: "Switch off Events?" });
    await expect(warning).toContainText("Event reimbursements (needs Events)");
    await warning.getByRole("button", { name: "Cancel" }).click();
    expect((await claims()).map((row) => row.state), "the claim is still there").toEqual(["approved"]);
  });
  await phone.close();
});
