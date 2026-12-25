import { expect, test, type Locator, type Page } from "@playwright/test";

import { compactWizard, openQueue, scanBox, uploadPhoto, ownText } from "../helpers";
import { StaffApi, memberArea, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, acceptedRequest, auditRows, evidence, expectAudit, expectNoSideScroll, expectPlainWords, expectStock,
  findRequest, finishedRequest, makeReadyToBorrow, newContainer, newMember, newPerson, newProduct, newStaff, requestStatus, secondSpace, space,
  withModuleOff,
} from "./support-a";

// J06: the front desk hands three over, takes one back whole and one damaged, and declares the last one lost.
// lending-journey.spec returns everything in one go as a manager; hard-rules.spec covers "no photo, no issue".

const rowFor = (page: Page, purpose: string): Locator => page.getByRole("article").filter({ hasText: purpose });

async function openIssue(page: Page, purpose: string): Promise<Locator> {
  await openQueue(page, "accepted");
  await rowFor(page, purpose).getByRole("button", { name: "Start handover" }).click();
  const dialog = page.getByRole("dialog", { name: /^Issue request #/ });
  await compactWizard(dialog);
  return dialog;
}

async function openReturn(page: Page, purpose: string): Promise<Locator> {
  await openQueue(page, "active");
  await rowFor(page, purpose).getByRole("button", { name: "Record return" }).click();
  const dialog = page.getByRole("dialog", { name: /^Return request #/ });
  await compactWizard(dialog);
  return dialog;
}

test("the front desk issues three, takes back one sound and one damaged, and declares the last one lost", async ({ browser, request }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey clamp set", 5);
  const box = await newContainer(staff, "Journey crate");
  const borrower = await newMember(staff, "Carrier");
  const member = await makeReadyToBorrow(staff, borrower);
  const helper = await newStaff(request, staff, "Desk", "handover");
  const purpose = unique("Bench build");
  const loan = await acceptedRequest(staff, member, purpose, item.id, 3);
  await expectStock(staff, item.id, { available_quantity: 2, reserved_quantity: 3 });

  const elsewhere = await secondSpace(request);
  const foreignBox = await newContainer(elsewhere, "Somebody else's crate");

  const page = await newPerson(browser, PHONE);
  const phone = await newPerson(browser, PHONE);
  try {
    await staffConsole(page, "requests?queue=accepted", helper.account);
    const issue = await openIssue(page, purpose);
    await expectNoSideScroll(page);
    // The desk hands over; it does not decide or edit.
    await expect(page.getByRole("button", { name: "Accept", exact: true })).toHaveCount(0);

    await issue.getByLabel("Box QR payload").fill(foreignBox.code);
    await issue.getByRole("button", { name: "Check box QR" }).click();
    await expectPlainWords(issue.getByRole("alert").first());
    const confirm = issue.getByRole("button", { name: "Confirm issue" });
    await expect(confirm).toBeDisabled();
    await scanBox(issue, box.code);
    await issue.getByLabel("I checked the borrower against this request").check();
    await expect(confirm, "no photo, no handover").toBeDisabled();
    await uploadPhoto(issue);
    await confirm.click();
    await expect(issue.getByRole("heading", { name: /^Issued to/ })).toBeVisible({ timeout: 20_000 });
    await expect(issue.getByText(`${item.name}: 3 issued`).first()).toBeVisible();
    await issue.getByRole("button", { name: "Done" }).click();
    expect(await requestStatus(member, loan.token)).toBe("issued");
    await expectStock(staff, item.id, { available_quantity: 2, reserved_quantity: 0, issued_quantity: 3 });
    await expectAudit(staff, "box.assigned", loan.id, helper.userId);

    const back = await openReturn(page, purpose);
    const confirmReturn = back.getByRole("button", { name: "Confirm return" });
    await scanBox(back, box.code);
    await back.getByLabel("I checked the borrower against this request").check();
    await back.getByRole("spinbutton", { name: "Returned" }).fill("1");
    await back.getByRole("spinbutton", { name: "Damaged" }).fill("1");
    await back.getByRole("spinbutton", { name: "Missing" }).fill("0");
    await expect(confirmReturn, "no photo, no return").toBeDisabled();
    await uploadPhoto(back);
    await expect(confirmReturn, "no remark, no return").toBeDisabled();
    await back.getByLabel("Return remark (required)").fill("One jaw is bent, one is still out.");
    await confirmReturn.click();
    await expect(back.getByText(`${item.name}: 1 returned, 1 damaged, 0 missing`).first()).toBeVisible({ timeout: 20_000 });
    await expectNoSideScroll(page);
    await back.getByRole("button", { name: "Done" }).click();
    expect(await requestStatus(member, loan.token)).toBe("partially_returned");
    await expectStock(staff, item.id, { available_quantity: 3, issued_quantity: 1, damaged_quantity: 1 });

    const last = await openReturn(page, purpose);
    await last.getByRole("button", { name: "Declare it lost" }).click();
    const lost = page.getByRole("dialog", { name: `Declare lost · request #${loan.id}` });
    await expect(lost.getByRole("checkbox", { name: `${item.name} · 1 still out` })).toBeChecked();
    await lost.getByRole("button", { name: "Declare lost", exact: true }).click();
    await expect(ownText(lost, "Add a remark: what happened and who was contacted.")).toBeVisible();
    await lost.getByLabel("Reason").selectOption({ label: "The borrower reported it lost" });
    await lost.getByLabel("Remark").fill("Left on the train; borrower phoned today.");
    await lost.getByRole("button", { name: "Declare lost", exact: true }).click();
    await expect(lost).toBeHidden({ timeout: 15_000 });
    await expect(rowFor(page, purpose)).toHaveCount(0);

    expect(await requestStatus(member, loan.token)).toBe("closed_with_issue");
    await expectStock(staff, item.id, { available_quantity: 3, issued_quantity: 0, damaged_quantity: 1, lost_quantity: 1 });
    await expectAudit(staff, "request.partially_returned", loan.id, helper.userId);
    await expectAudit(staff, "request.closed_with_issue", loan.id, helper.userId);

    const row = await finishedRequest(staff, loan.id);
    expect(row.return_evidence_ids, "one return photo, used once").toHaveLength(1);
    for (const photo of [row.issue_evidence_id!, ...row.return_evidence_ids]) await expectAudit(staff, "evidence.attached", photo);

    await memberArea(phone, "loans/history", borrower.account);
    const mine = phone.getByRole("article", { name: `Request #${loan.id}` });
    await expect(mine.getByText("Returned 1")).toBeVisible({ timeout: 15_000 });
    await expect(mine.getByText("Damaged 1")).toBeVisible();
    await expect(mine.getByText("Missing 1")).toBeVisible();
    await expectNoSideScroll(phone);

    // Item editing is not part of the desk's work.
    await page.goto(space(`admin/inventory?item=${item.id}`));
    await expect(page.getByRole("main")).toBeVisible();
    await expect(page.getByRole("button", { name: /^(Edit|Edit item|Add item)$/ })).toHaveCount(0);
    const desk = await StaffApi.open(request, helper.account);
    expect((await desk.call("PATCH", `/admin/inventory/${item.id}`, { name: "Renamed by the desk" }, false)).status).toBe(403);
  } finally {
    await page.context().close();
    await phone.context().close();
  }
});

test("two people issue the same request: one succeeds, the other is told it has moved on", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey sander", 2);
  const box = await newContainer(staff, "Race crate");
  const member = await makeReadyToBorrow(staff, await newMember(staff, "Racer"));
  const keeper = await newStaff(request, staff, "Stock", "inventory_manager");
  const purpose = unique("Race");
  const loan = await acceptedRequest(staff, member, purpose, item.id, 1);
  const page = await newPerson(browser, DESK);
  try {
    await staffConsole(page, "requests?queue=accepted", keeper.account);
    const dialog = await openIssue(page, purpose);
    await scanBox(dialog, box.code);
    await dialog.getByLabel("I checked the borrower against this request").check();
    await uploadPhoto(dialog);

    await staff.post(`/admin/requests/${loan.id}/assign-box`, { box_code: box.code });
    const photo = await evidence(staff, "issue");
    const over = await staff.call("POST", `/admin/requests/${loan.id}/issue`, {
      evidence_id: photo, issue_quantities: Object.fromEntries((await findRequest(staff, "accepted-requests", purpose))!.items.map((line) => [line.id, 2])),
    }, false);
    expect(over.status, "more than was accepted").toBeGreaterThanOrEqual(400);
    expect(over.status).toBeLessThan(500);
    await staff.post(`/admin/requests/${loan.id}/issue`, { evidence_id: photo });

    await dialog.getByRole("button", { name: "Confirm issue" }).click();
    await expect(dialog.getByText(/This has already moved on: someone else may have acted on it\./).first()).toBeVisible({ timeout: 15_000 });
    await dialog.getByRole("button", { name: "Close", exact: true }).first().click();
    await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 1 });
    expect(await auditRows(staff, "evidence.attached", photo)).toHaveLength(1);
  } finally { await page.context().close(); }
});

test("with the handover module off, managers still issue from Requests", async ({ page, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey router", 1);
  const box = await newContainer(staff, "Plain crate");
  const member = await makeReadyToBorrow(staff, await newMember(staff, "Regular"));
  const purpose = unique("Module off");
  const loan = await acceptedRequest(staff, member, purpose, item.id, 1);
  await withModuleOff(staff, "guest_handover", async () => {
    const desk = await staff.call<{ code?: string }>("GET", `/guest-admin/makerspace/${staff.makerspaceId}/active-loans`, undefined, false);
    expect(desk.status, "the front-desk address is closed").toBe(404);
    await staffConsole(page, "requests?queue=accepted");
    const dialog = await openIssue(page, purpose);
    await scanBox(dialog, box.code);
    await dialog.getByLabel("I checked the borrower against this request").check();
    await uploadPhoto(dialog);
    await dialog.getByRole("button", { name: "Confirm issue" }).click();
    await expect(dialog.getByRole("heading", { name: /^Issued to/ })).toBeVisible({ timeout: 20_000 });
  });
  expect(await requestStatus(member, loan.token)).toBe("issued");
  await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });
});
