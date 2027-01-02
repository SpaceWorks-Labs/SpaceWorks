import { expect, test, type Locator, type Page } from "@playwright/test";

import { EVIDENCE_FIXTURE, ownText } from "../helpers";
import { StaffApi, escapeRegExp, staffConsole, unique } from "../r2";
import {
  PHONE, allRows, evidence, expectAudit, expectNoSideScroll, expectPlainWords, expectStock, makeReadyToBorrow, newMember,
  newPerson, newProduct, newStaff, newUnits, platformApi, withJoining,
} from "./support-a";

// J07: the front desk lends straight from the shelf, on a phone: a tool with a sticker and two of a counted item,
// returned in two goes, then once more to a walk-in who has no account. r3-edit-lending.spec edits the form and stops
// before the handout is recorded.

type Loan = {
  id: number; status: string; target_label: string; issue_evidence_id: number; return_evidence_id: number | null;
  return_items: { product_name: string; remaining_quantity: number }[];
};

const loans = (staff: StaffApi) => allRows<Loan>(staff, `/admin/makerspace/${staff.makerspaceId}/direct-loans`);

async function pick(scope: Locator, label: string | RegExp, text: string) {
  await scope.getByRole("combobox", { name: label }).fill(text);
  await scope.getByRole("option", { name: new RegExp(escapeRegExp(text)) }).first().click();
}

async function newHandout(page: Page): Promise<Locator> {
  await page.getByRole("button", { name: "New handout" }).first().click();
  const dialog = page.getByRole("dialog", { name: "Guided direct handout" });
  // The browser keeps the desk's choice of view, so the second handout opens compact already.
  const compact = dialog.getByRole("button", { name: "Compact view" });
  await expect(compact.or(dialog.getByRole("button", { name: "Guided view" }))).toBeVisible();
  if (await compact.isVisible()) await compact.click();
  return dialog;
}

test("the desk lends a stickered tool and two counted items, takes them back in two goes, and serves a walk-in", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("qr_management");
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout");
  const { item: saw, units: [unit] } = await newUnits(staff, "Journey jigsaw", 1, { public_self_checkout_enabled: true });
  const blades = await newProduct(staff, "Journey blades", 6, { public_self_checkout_enabled: true });
  const borrower = await newMember(staff, "Walter");
  await makeReadyToBorrow(staff, borrower);
  const helper = await newStaff(request, staff, "Counter", "handover");
  const remark = unique("For the shelf build");
  const page = await newPerson(browser, PHONE);
  try {
    await staffConsole(page, "direct", helper.account);
    await expect(page.getByRole("heading", { name: "Direct handout", level: 1 })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(page);
    const dialog = await newHandout(page);
    const issue = dialog.getByRole("button", { name: "Issue direct handout" });
    await expect(issue).toBeDisabled();
    await pick(dialog, "Borrowing member", borrower.account.username);
    await expect(ownText(dialog, "Upload an issue photo before issuing.")).toBeVisible();
    await expect(ownText(dialog, "Add at least one item, QR payload, or container before issuing.")).toBeVisible();
    await dialog.getByRole("button", { name: "Add item" }).click();
    await pick(dialog, "Product", blades.name);
    await dialog.getByRole("spinbutton", { name: "Quantity" }).fill("2");
    await dialog.getByLabel("QR payloads").fill(unit.qr.payload);
    await dialog.getByLabel("Issue remark").fill(remark);
    await expect(issue, "no photo, no handout").toBeDisabled();
    await dialog.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
    await expect(ownText(dialog, "Photo uploaded")).toBeVisible({ timeout: 20_000 });
    await expectNoSideScroll(page);
    await issue.click();
    const recorded = page.getByText(/^Handout #\d+ recorded for /).first();
    await expect(recorded).toBeVisible({ timeout: 20_000 });
    const id = Number((await recorded.innerText()).match(/#(\d+)/)![1]);

    await expectStock(staff, saw.id, { available_quantity: 0, issued_quantity: 1 });
    await expectStock(staff, blades.id, { available_quantity: 4, issued_quantity: 2 });
    const open = (await loans(staff)).find((loan) => loan.id === id);
    expect(open).toMatchObject({ status: "checked_out" });
    await expectAudit(staff, "evidence.attached", open!.issue_evidence_id, helper.userId);

    // The same sticker cannot leave twice.
    const second = await newMember(staff, "Second");
    await makeReadyToBorrow(staff, second);
    const busy = await staff.call("POST", `/admin/makerspace/${staff.makerspaceId}/direct-loans`, {
      borrower_id: second.userId, evidence_id: await evidence(staff, "issue"), qr_payloads: [unit.qr.payload],
    }, false);
    expect(busy.status, "a tool that is out").toBeGreaterThanOrEqual(400);
    expect(busy.status).toBeLessThan(500);

    // Only the blades come back today.
    const takeBack = async (partial: boolean, returned: [string, string][], notes: string) => {
      await page.getByRole("main").getByRole("button", { name: "Return", exact: true }).first().click();
      const back = page.getByRole("dialog", { name: /^Return / });
      if (partial) await back.getByLabel("Return only some items").check();
      for (const [name, value] of returned) {
        const field = back.getByRole("combobox", { name }).or(back.getByLabel(name, { exact: true })).first();
        if ((await field.getAttribute("type")) === "number") await field.fill(value);
        else await field.selectOption({ label: value });
      }
      await back.getByRole("button", { name: "Next", exact: true }).click();
      await expect(back.getByRole("button", { name: "Next", exact: true }), "no photo, no return").toBeDisabled();
      await back.getByLabel("Return photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
      await expect(ownText(back, "Photo uploaded")).toBeVisible({ timeout: 20_000 });
      const scan = back.getByLabel("Return QR scan", { exact: true });
      if (await scan.isVisible()) await scan.fill(unit.qr.payload);
      await back.getByRole("button", { name: "Next", exact: true }).click();
      const submit = back.getByRole("button", { name: "Submit return" });
      await expect(submit, "no notes, no return").toBeDisabled();
      await back.getByLabel("Return notes").fill(notes);
      await expectNoSideScroll(page);
      await submit.click();
      await expect(back).toBeHidden({ timeout: 20_000 });
    };
    await page.getByRole("textbox", { name: "Search borrowers" }).or(page.getByRole("searchbox", { name: "Search borrowers" })).first().fill(borrower.account.username);
    await expect(ownText(page, new RegExp(`Handout #${id} `))).toBeVisible();
    await takeBack(true, [[unit.asset_tag, "Not returned now"], ["Returned", "2"]], "Blades back, saw still in use.");
    await expectStock(staff, blades.id, { available_quantity: 6, issued_quantity: 0 });
    await expectStock(staff, saw.id, { available_quantity: 0, issued_quantity: 1 });
    await takeBack(false, [[unit.asset_tag, "Returned"]], "Saw back and working.");
    await expectStock(staff, saw.id, { available_quantity: 1, issued_quantity: 0 });
    const closed = (await loans(staff)).find((loan) => loan.id === id);
    expect(closed?.status).toBe("returned");
    await expectAudit(staff, "evidence.attached", closed!.return_evidence_id!, helper.userId);

    // A person without an account: only a name is kept, and staff witness the waiver.
    await withJoining(staff, { join_mode: "open", payment_timing: "after_activation", joining_fee: "0", application_schema: null, default_plan: null }, async () => {
      const visitor = unique("Wanda Walkin");
      const walkIn = await newHandout(page);
      await walkIn.getByRole("button", { name: "Not a member yet? Add a walk-in" }).click();
      await walkIn.getByLabel("Name", { exact: true }).fill(visitor);
      await walkIn.getByRole("button", { name: "Add walk-in", exact: true }).click();
      const waiver = walkIn.getByRole("button", { name: "Record witnessed waiver acceptance" });
      const accepted = walkIn.getByText("This member has accepted the current waiver.");
      await expect(waiver.or(accepted).first()).toBeVisible({ timeout: 15_000 });
      if (await waiver.isVisible()) {
        await waiver.click();
        await page.getByRole("dialog", { name: new RegExp(`^Did ${escapeRegExp(visitor)} accept`) }).getByRole("button", { name: "Record acceptance" }).click();
        await expect(accepted).toBeVisible({ timeout: 15_000 });
      }
      await walkIn.getByRole("button", { name: "Add item" }).click();
      await pick(walkIn, "Product", blades.name);
      await walkIn.getByRole("spinbutton", { name: "Quantity" }).fill("1");
      await walkIn.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
      await expect(ownText(walkIn, "Photo uploaded")).toBeVisible({ timeout: 20_000 });
      await walkIn.getByRole("button", { name: "Issue direct handout" }).click();
      await expect(ownText(page, new RegExp(`^Handout #\\d+ recorded for ${escapeRegExp(visitor)}`))).toBeVisible({ timeout: 20_000 });
      await expectStock(staff, blades.id, { available_quantity: 5, issued_quantity: 1 });
    });
  } finally { await page.context().close(); }
});

test("a restricted borrower gets nothing, and the photo is not used up", async ({ page, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout");
  const item = await newProduct(staff, "Journey drill bits", 3, { public_self_checkout_enabled: true });
  const borrower = await newMember(staff, "Blocked");
  await makeReadyToBorrow(staff, borrower);
  await page.setViewportSize(PHONE);
  await staffConsole(page, "direct");
  const dialog = await newHandout(page);
  await pick(dialog, "Borrowing member", borrower.account.username);
  await dialog.getByRole("button", { name: "Add item" }).click();
  await pick(dialog, "Product", item.name);
  await dialog.getByLabel("Issue photo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
  await expect(ownText(dialog, "Photo uploaded")).toBeVisible({ timeout: 20_000 });
  // Access is taken away while the form is open, which is when a stale screen matters.
  const platform = await platformApi(request);
  await platform.post(`/admin/users/${borrower.userId}/restrict`, { status: "restricted", reason: "Unreturned tools (browser journey)" });
  await dialog.getByRole("button", { name: "Issue direct handout" }).click();
  await expectPlainWords(dialog.getByRole("alert").first());
  await expectStock(staff, item.id, { available_quantity: 3, issued_quantity: 0 });
  expect((await loans(staff)).some((loan) => loan.return_items.some((line) => line.product_name === item.name))).toBe(false);
});
