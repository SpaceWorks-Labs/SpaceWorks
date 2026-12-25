import { expect, test, type Page } from "@playwright/test";

import { SEED, openQueue, ownText } from "../helpers";
import { StaffApi, memberArea, staffConsole, uiSignIn, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectStock, findRequest, fromMenu, makeReadyToBorrow,
  newMember, newPerson, newProduct, platformApi, requestStatus, space, submitRequest, withFeaturesOff,
} from "./support-a";

// J04: a member asks to borrow on a phone, staff say no with a reason, and the member reads that reason.
// homepage-request.spec stops at the purpose field; request-lifecycle.spec submits through the API and accepts.

async function openItem(page: Page, id: number) {
  await page.goto(space(`items/${id}`));
  await page.getByRole("button", { name: "Request", exact: true }).click();
  await expect(page.getByRole("spinbutton", { name: "Quantity" })).toBeVisible();
}

test("a member asks for two on a phone, sees it waiting, and reads why staff said no", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey clamp", 5);
  const person = await newMember(staff, "Asker");
  const member = await makeReadyToBorrow(staff, person);
  const purpose = unique("Glue-up");
  const reason = "Please take the woodwork induction first.";
  const page = await newPerson(browser, PHONE);
  const desk = await newPerson(browser, DESK);
  try {
    await staffConsole(desk);
    await memberArea(page, "", person.account);
    await openItem(page, item.id);
    // The field itself holds the request inside what there is.
    await page.getByRole("spinbutton", { name: "Quantity" }).fill("6");
    await page.getByRole("spinbutton", { name: "Quantity" }).blur();
    await expect(page.getByRole("spinbutton", { name: "Quantity" })).toHaveValue("5");
    await page.getByRole("spinbutton", { name: "Quantity" }).fill("2");
    const submit = page.getByRole("button", { name: "Submit request" });
    await expect(submit, "a request needs a purpose").toBeDisabled();
    await page.getByLabel("Request purpose").fill(purpose);
    await expectNoSideScroll(page);
    await submit.dblclick();
    await expect(page.getByRole("heading", { name: "Request submitted" })).toBeVisible({ timeout: 15_000 });

    const row = await findRequest(staff, "pending-requests", purpose);
    expect(row, "staff have the request").toMatchObject({ status: "pending_approval", items: [{ requested_quantity: 2 }] });
    const pending = await staff.get<{ results: { requested_for: string }[] }>(`/admin/makerspace/${staff.makerspaceId}/pending-requests?search=${encodeURIComponent(purpose)}`);
    expect(pending.results.filter((entry) => entry.requested_for === purpose), "a double tap makes one request").toHaveLength(1);
    await expectAudit(staff, "request.submitted", row!.id, person.userId);

    await page.getByRole("link", { name: "My requests" }).click();
    const mine = page.getByRole("article", { name: `Request #${row!.id}` });
    await expect(mine).toBeVisible({ timeout: 15_000 });
    await expect(mine.getByText("Requested 2")).toBeVisible();
    await expectNoSideScroll(page);

    // The desk was open before the request came in.
    await openQueue(desk, "pending");
    const waiting = desk.getByRole("article").filter({ hasText: purpose });
    await expect(waiting).toBeVisible();
    await fromMenu(desk, waiting, "Reject");
    const dialog = desk.getByRole("dialog", { name: `Reject request #${row!.id}` });
    await dialog.getByRole("button", { name: "Reject request" }).click();
    await expect(ownText(dialog, "Reason is required.")).toBeVisible();
    await dialog.getByLabel("Reason").fill(reason);
    await dialog.getByRole("button", { name: "Reject request" }).click();
    await expect(dialog).toBeHidden({ timeout: 15_000 });
    await expect(waiting).toHaveCount(0);

    await expectAudit(staff, "request.rejected", row!.id);
    await expectStock(staff, item.id, { available_quantity: 5, reserved_quantity: 0 });
    await page.reload();
    await expect(mine.getByText("Rejected", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(mine.getByText(reason), "the member is told why").toBeVisible();
  } finally {
    await page.context().close();
    await desk.context().close();
  }
  const { public_token } = await submitRequest(member, unique("Second try"), [{ product_id: item.id, quantity: 1 }]);
  expect(await requestStatus(member, public_token), "a rejection does not block the next request").toBe("pending_approval");
});

test("more than there is, and a restricted member, are refused in plain words and leave no request", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey vice", 2);
  const person = await newMember(staff, "Restricted");
  const member = await makeReadyToBorrow(staff, person);
  const tooMany = await member.call<unknown>("POST", `/public/${SEED.slug}/requests`,
    { requested_for: unique("Too many"), items: [{ product_id: item.id, quantity: 3 }] }, false);
  expect(tooMany.status, JSON.stringify(tooMany.body)).toBeGreaterThanOrEqual(400);
  expect(tooMany.status).toBeLessThan(500);

  const platform = await platformApi(request);
  await platform.post(`/admin/users/${person.userId}/restrict`, { status: "restricted", reason: "Overdue tools (browser journey)" });
  const purpose = unique("While restricted");
  const page = await newPerson(browser, PHONE);
  try {
    // A restricted person may sign in, and sees only what they owe (decision 361).
    await uiSignIn(page, person.account, space("member"), page.getByRole("heading", { name: /^Payments · / }));
    await openItem(page, item.id);
    await expect(ownText(page, /^Your account is restricted at this space\./)).toBeVisible({ timeout: 15_000 });
    await page.getByLabel("Request purpose").fill(purpose);
    await expect(page.getByRole("button", { name: "Submit request" })).toBeDisabled();
  } finally { await page.context().close(); }
  const direct = await member.call<{ code?: string }>("POST", `/public/${SEED.slug}/requests`,
    { requested_for: purpose, items: [{ product_id: item.id, quantity: 1 }] }, false);
  // The session itself is refused for everything but the person's own charges (accounts/restricted_admission.py).
  expect(direct.status).toBe(401);
  expect(direct.body.code).toBe("account_restricted");
  expect(await findRequest(staff, "pending-requests", purpose)).toBeUndefined();
  await expectStock(staff, item.id, { available_quantity: 2, reserved_quantity: 0 });
});

test("with lending off there is no request button and a direct request is refused", async ({ browser, request }) => {
  test.setTimeout(120_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey level", 3);
  const person = await newMember(staff, "Early");
  const member = await makeReadyToBorrow(staff, person);
  await withFeaturesOff(staff, ["loans.enabled"], async () => {
    const page = await newPerson(browser, PHONE);
    try {
      await page.goto(space(`items/${item.id}`));
      await expect(page.getByRole("heading", { name: item.name, level: 1 })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Request", exact: true })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Submit request" })).toHaveCount(0);
    } finally { await page.context().close(); }
    const refused = await member.call("POST", `/public/${SEED.slug}/requests`,
      { requested_for: unique("Off"), items: [{ product_id: item.id, quantity: 1 }] }, false);
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect(refused.status).toBeLessThan(500);
  });
});
