import { expect, test, type Page } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { StaffApi, escapeRegExp, memberArea, unique } from "../r2";
import {
  DESK, PHONE, attachPhoto, auditRows, expectAudit, expectNoSideScroll, expectPlainWords, expectStock, finishedRequest,
  makeReadyToBorrow, newContainer, newMember, newPerson, newProduct, newUnits, space, withFeaturesOff, withModuleOff, wrongCode,
} from "./support-a";
import { ownText } from "../helpers";

// J08: a member takes a tool off the shelf and brings it back alone, with only a phone; then the same with a kit whose
// part is missing. r3-ux-a-hardware.spec checks the order of the steps (photo first, notes first) and stops before the
// checkout; these tests finish it. The code on the label is typed, because a test browser has no camera to point.

const checkoutPath = space("checkout");

async function typeCode(page: Page, payload: string) {
  await page.getByRole("textbox", { name: "Or type the code on the label" }).fill(payload);
  await page.getByRole("button", { name: "Use code", exact: true }).click();
}

async function addPhoto(page: Page, label: "Issue photo" | "Return photo") {
  await attachPhoto(page, label);
  await expect(page.getByRole("main").getByText("Photo uploaded", { exact: true })).toBeVisible({ timeout: 20_000 });
}

async function returnTool(page: Page, payload: string, notes: string) {
  await page.goto(checkoutPath);
  await page.getByRole("radio", { name: "Return" }).click();
  await addPhoto(page, "Return photo");
  await page.getByLabel("Return condition notes").fill(notes);
  await typeCode(page, payload);
}

/** The borrower's newest self-checkout request, from the audit trail (its target is the request). */
async function latestLoan(staff: StaffApi, borrowerId: number, action = "public_tool.checked_out"): Promise<string> {
  const rows = (await auditRows(staff, action)).filter((row) => row.actor === borrowerId);
  expect(rows.length, `an audit entry "${action}" by the borrower`).toBeGreaterThan(0);
  return rows.sort((a, b) => b.id - a.id)[0].target_id;
}

for (const [size, viewport] of [["phone", PHONE], ["desktop", DESK]] as const) {
  test(`a member checks a tool out and brings it back (${size})`, async ({ browser, request }) => {
    test.setTimeout(180_000);
    const staff = await StaffApi.open(request);
    await staff.installModules("qr_management");
    await staff.enableFeatures("loans.enabled", "inventory.self_checkout");
    const { item, units: [unit] } = await newUnits(staff, "Journey heat gun", 1, { public_self_checkout_enabled: true });
    await staff.patch(`/admin/assets/${unit.id}`, { public_self_checkout_enabled: true });
    const borrower = await newMember(staff, "Selma");
    await makeReadyToBorrow(staff, borrower);
    const other = await newMember(staff, "Otto");
    await makeReadyToBorrow(staff, other);
    const page = await newPerson(browser, viewport);
    try {
      await memberArea(page, "", borrower.account);
      await page.goto(checkoutPath);
      await expect(page.getByRole("heading", { name: "Borrow or return a tool" })).toBeVisible({ timeout: 15_000 });
      await addPhoto(page, "Issue photo");
      await typeCode(page, unit.qr.payload);
      await expect(page.getByRole("heading", { name: "You've got it." })).toBeVisible({ timeout: 20_000 });
      await expect(page.getByRole("heading", { name: item.name })).toBeVisible();
      await expectNoSideScroll(page);
      await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });
      const loan = await latestLoan(staff, borrower.userId);

      // The tool is out: nobody can take it, and nobody else can give it back.
      await page.getByRole("button", { name: "Borrow another" }).click();
      await addPhoto(page, "Issue photo");
      await typeCode(page, unit.qr.payload);
      await expectPlainWords(page.getByRole("main").getByRole("alert").first());
      await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });
      const stranger = await newPerson(browser, viewport);
      try {
        await memberArea(stranger, "", other.account);
        await returnTool(stranger, unit.qr.payload, "Found it on the bench.");
        await expectPlainWords(stranger.getByRole("main").getByRole("alert").first());
        await expect(stranger.getByRole("heading", { name: "Returned. Thanks!" })).toHaveCount(0);
      } finally { await stranger.context().close(); }
      await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });

      await returnTool(page, unit.qr.payload, "Clean, nozzle back in the box.");
      await expect(page.getByRole("heading", { name: "Returned. Thanks!" })).toBeVisible({ timeout: 20_000 });
      await expectNoSideScroll(page);
      await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 0 });
      await expectAudit(staff, "public_tool.checked_out", loan, borrower.userId);
      await expectAudit(staff, "public_tool.returned", loan, borrower.userId);

      // Two photos, one for each direction, both the borrower's.
      const photos = await finishedRequest(staff, loan);
      expect(photos.issue_evidence_id).toBeTruthy();
      expect(photos.return_evidence_ids).toHaveLength(1);

      // A revoked label opens nothing.
      await staff.post(`/admin/qr/${unit.qr.id}/revoke`);
      await page.goto(checkoutPath);
      await addPhoto(page, "Issue photo");
      await typeCode(page, unit.qr.payload);
      await expectPlainWords(page.getByRole("main").getByRole("alert").first());
      await expect(page.getByRole("button", { name: "Scan again", exact: true })).toBeEnabled();
      await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 0 });
    } finally { await page.context().close(); }
  });
}

test("a kit is counted out and back, and the missing part is put on record", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("containers", "qr_management");
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout", "loans.kit_checklist");
  const box = await newContainer(staff, "Journey soldering kit");
  await staff.patch(`/admin/containers/${box.id}`, { kit_components: [
    { key: crypto.randomUUID(), label: "Tips", quantity: 3 }, { key: crypto.randomUUID(), label: "Stand", quantity: 1 },
  ] });
  const item = await newProduct(staff, "Journey solder iron", 1, { public_self_checkout_enabled: true, box: box.id });
  const borrower = await newMember(staff, "Kit");
  await makeReadyToBorrow(staff, borrower);
  const count = (page: Page, part: string) =>
    page.getByRole("group", { name: "Kit component counts" }).getByLabel(new RegExp(`${escapeRegExp(box.label)}: ${part} `));
  const page = await newPerson(browser, PHONE);
  try {
    await memberArea(page, "", borrower.account);
    await page.goto(checkoutPath);
    await addPhoto(page, "Issue photo");
    await typeCode(page, box.code);
    const confirm = page.getByRole("button", { name: "Confirm checkout" });
    await expect(confirm, "nothing leaves before the parts are counted").toBeDisabled();
    await count(page, "Tips").fill("3");
    await expect(confirm).toBeDisabled();
    await count(page, "Stand").fill("1");
    await expectNoSideScroll(page);
    await confirm.click();
    await expect(page.getByRole("heading", { name: "You've got it." })).toBeVisible({ timeout: 20_000 });
    await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });
    const loan = await latestLoan(staff, borrower.userId);

    await returnTool(page, box.code, "One tip went missing.");
    await count(page, "Tips").fill("2");
    await count(page, "Stand").fill("1");
    await page.getByRole("button", { name: "Confirm return" }).click();
    await expect(page.getByRole("heading", { name: "Returned. Thanks!" })).toBeVisible({ timeout: 20_000 });
    await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 0 });
    await expectAudit(staff, "kit.component_missing", loan, borrower.userId);
  } finally { await page.context().close(); }
});

test("a visitor without an account proves an email address and takes a tool", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("qr_management");
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout", "inventory.contact_self_checkout");
  const { item, units: [unit] } = await newUnits(staff, "Journey lamp", 1, { public_self_checkout_enabled: true });
  await staff.patch(`/admin/assets/${unit.id}`, { public_self_checkout_enabled: true });
  const name = unique("Vic Visitor");
  const email = `${name.toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local`;
  await withModuleOff(staff, "member_accounts", async () => {
    const page = await newPerson(browser, PHONE);
    try {
      await page.goto(checkoutPath);
      await page.getByLabel("Your name (shown publicly)").fill(name);
      await page.getByLabel("Phone (staff only)").fill("+15555550143");
      await page.getByLabel("Email (staff only)").fill(email);
      const mail = watchConsoleMail(email, "Verify your email");
      await page.getByRole("button", { name: "Email me a code" }).click();
      // Finding F2 of the journey map: today an error shows here although the message was sent.
      await expect(page.getByText("We sent a 6-digit code to that address. It expires in 10 minutes.")).toBeVisible({ timeout: 15_000 });
      const code = await mail.code();
      await page.getByLabel("Email code").fill(code);
      await addPhoto(page, "Issue photo");
      await page.getByLabel("Email code").fill(wrongCode(code));
      await typeCode(page, unit.qr.payload);
      await expectPlainWords(page.getByRole("main").getByRole("alert").first());
      await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 0 });

      await page.reload();
      await page.getByLabel("Your name (shown publicly)").fill(name);
      await page.getByLabel("Phone (staff only)").fill("+15555550143");
      await page.getByLabel("Email (staff only)").fill(email);
      await page.getByLabel("Email code").fill(code);
      await addPhoto(page, "Issue photo");
      await typeCode(page, unit.qr.payload);
      await expect(page.getByRole("heading", { name: "You've got it." })).toBeVisible({ timeout: 20_000 });
      await expectNoSideScroll(page);
      await expectStock(staff, item.id, { available_quantity: 0, issued_quantity: 1 });
    } finally { await page.context().close(); }
  });
});

test("with self-checkout off the page says so, and a tool already out can still come back", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("qr_management");
  await staff.enableFeatures("loans.enabled", "inventory.self_checkout");
  const { item, units: [unit] } = await newUnits(staff, "Journey level", 1, { public_self_checkout_enabled: true });
  await staff.patch(`/admin/assets/${unit.id}`, { public_self_checkout_enabled: true });
  const borrower = await newMember(staff, "Late");
  await makeReadyToBorrow(staff, borrower);
  const nobody = await newMember(staff, "Empty");
  await makeReadyToBorrow(staff, nobody);
  const page = await newPerson(browser, PHONE);
  const empty = await newPerson(browser, PHONE);
  try {
    await memberArea(page, "", borrower.account);
    await memberArea(empty, "", nobody.account);
    await page.goto(checkoutPath);
    await addPhoto(page, "Issue photo");
    await typeCode(page, unit.qr.payload);
    await expect(page.getByRole("heading", { name: "You've got it." })).toBeVisible({ timeout: 20_000 });
    await withFeaturesOff(staff, ["inventory.self_checkout"], async () => {
      await empty.goto(checkoutPath);
      await expect(empty.getByText(/^Self-checkout isn't on at /)).toBeVisible({ timeout: 15_000 });
      await expect(empty.getByLabel("Issue photo", { exact: true })).toHaveCount(0);

      await page.goto(checkoutPath);
      await expect(ownText(page, "Self-checkout is switched off. You can still return a tool.")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("radio", { name: "Borrow" })).toHaveCount(0);
      await addPhoto(page, "Return photo");
      await page.getByLabel("Return condition notes").fill("Back on the shelf.");
      await typeCode(page, unit.qr.payload);
      await expect(page.getByRole("heading", { name: "Returned. Thanks!" })).toBeVisible({ timeout: 20_000 });
      await expectStock(staff, item.id, { available_quantity: 1, issued_quantity: 0 });
    });
  } finally {
    await page.context().close();
    await empty.context().close();
  }
});
