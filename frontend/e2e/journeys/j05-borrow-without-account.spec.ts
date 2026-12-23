import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { API_URL, SEED, openQueue } from "../helpers";
import { StaffApi, staffConsole, unique } from "../r2";
import { watchConsoleMail } from "../consoleMail";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectPlainWords, findRequest, newPerson, newProduct, space,
  withModuleOff, wrongCode,
} from "./support-a";

// J05: a visitor borrows without an account, in a space that has no member accounts. The emailed code is the only
// proof of who they are. No other spec fills in the contact form.

type Contact = { name: string; phone: string; email: string };

function visitor(label: string): Contact {
  const name = unique(label);
  return { name, phone: "+15555550142", email: `${name.toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local` };
}

async function openContactForm(page: Page, id: number) {
  await page.goto(space(`items/${id}`));
  await page.getByRole("button", { name: "Request", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Borrow something" })).toBeVisible({ timeout: 15_000 });
}

async function fillContact(page: Page, contact: Contact) {
  await page.getByLabel("Your name (shown publicly)").fill(contact.name);
  await page.getByLabel("Phone (staff only)").fill(contact.phone);
  await page.getByLabel("Email (staff only)").fill(contact.email);
}

const submitDirectly = (request: APIRequestContext, id: number, contact: Contact, code: string, purpose: string) =>
  request.post(`${API_URL}/api/v1/public/${SEED.slug}/requests`, { data: {
    contact_name: contact.name, contact_phone: contact.phone, contact_email: contact.email, email_code: code,
    requested_for: purpose, items: [{ product_id: id, quantity: 1 }],
  } });

test("a visitor proves an email address and borrows without an account", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.enableFeatures("loans.enabled");
  const item = await newProduct(staff, "Journey tent", 4);
  const contact = visitor("Vera Visitor");
  const purpose = unique("Camp weekend");
  await withModuleOff(staff, "member_accounts", async () => {
    const page = await newPerson(browser, PHONE);
    const desk = await newPerson(browser, DESK);
    try {
      await openContactForm(page, item.id);
      await expect(page.getByRole("link", { name: "Sign in to borrow" })).toHaveCount(0);
      await fillContact(page, contact);
      await page.getByLabel("Request purpose").fill(purpose);
      const submit = page.getByRole("button", { name: "Submit request" });
      await expect(submit, "no request without the emailed code").toBeDisabled();
      await expectNoSideScroll(page);

      const mail = watchConsoleMail(contact.email, "Verify your email");
      await page.getByRole("button", { name: "Email me a code" }).click();
      // Finding F2 of the journey map: today an error shows here although the message was sent.
      await expect(page.getByText("We sent a 6-digit code to that address. It expires in 10 minutes.")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("alert")).toHaveCount(0);
      const code = await mail.code();

      await page.getByLabel("Email code").fill(wrongCode(code));
      await submit.click();
      await expectPlainWords(page.getByRole("alert").first());
      expect(await findRequest(staff, "pending-requests", purpose), "a wrong code leaves no request").toBeUndefined();

      // The code belongs to one address: somebody else's does not open with it.
      const other = visitor("Oscar Other");
      expect((await submitDirectly(request, item.id, other, code, unique("Borrowed code"))).status()).toBe(400);

      await page.getByLabel("Email code").fill(code);
      await submit.click();
      await expect(page.getByRole("heading", { name: "Request submitted" })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("Staff will contact you by email or phone about the request.")).toBeVisible();

      const row = await findRequest(staff, "pending-requests", purpose);
      expect(row).toMatchObject({
        status: "pending_approval", requester_name: contact.name, requester_contact_email: contact.email, requester_contact_verified: true,
      });
      await expectAudit(staff, "request.submitted", row!.id);
      expect((await submitDirectly(request, item.id, contact, code, unique("Twice"))).status(), "one code, one request").toBe(400);

      // Staff see who to contact; the public pages never do.
      await staffConsole(desk);
      await openQueue(desk, "pending");
      await expect(desk.getByRole("article").filter({ hasText: purpose }).getByText(contact.name).first()).toBeVisible();
      for (const path of [`inventory/`, `inventory/${item.id}/`]) {
        const body = await (await request.get(`${API_URL}/api/v1/public/${SEED.slug}/${path}`)).text();
        expect(body, `${path} keeps the phone private`).not.toContain(contact.phone);
        expect(body, `${path} keeps the email private`).not.toContain(contact.email);
      }
    } finally {
      await page.context().close();
      await desk.context().close();
    }
  });

  // With member accounts back, the contact fields give way to signing in.
  const page = await newPerson(browser, PHONE);
  try {
    await page.goto(space(`items/${item.id}`));
    await page.getByRole("button", { name: "Request", exact: true }).click();
    await expect(page.getByRole("link", { name: "Sign in to borrow" })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByLabel("Email (staff only)")).toHaveCount(0);
  } finally { await page.context().close(); }
  expect((await submitDirectly(request, item.id, contact, "123456", unique("Accounts on"))).status()).toBe(401);
});
