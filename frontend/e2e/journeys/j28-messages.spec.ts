import { createHmac } from "node:crypto";
import { createServer, type IncomingHttpHeaders, type Server } from "node:http";

import { expect, test } from "@playwright/test";

import { alerts, ownText } from "../helpers";
import { StaffApi, rowsOf, staffConsole, unique } from "../r2";
import { DESK, PHONE, acceptedRequest, apiUrl, expectPlainWords, findRequest, makeReadyToBorrow, newMember, newProduct, submitRequest, withModuleOff } from "./support-a";
import { backendSetting, mailCount, moreAction, requireLocalStack } from "./support-b";

// J28, messages arrive. r3-edit-notifications.spec.ts covers a person's own channel choices. Mail goes to the console
// backend and is read from the local container's log. No test calls a real chat service.
//
// The signed-webhook test needs a local receiver. The backend rightly refuses every address that is not public https
// (integrations/webhook_validation.py), so it takes one DEBUG-only setting naming ONE exact extra origin:
//     WEBHOOK_TEST_RECEIVER=http://host.docker.internal:5198

test.setTimeout(240_000);
test.beforeAll(() => requireLocalStack());
type Log = { id: number; to_email: string; status: string; error: string; subject: string };
const logs = async (staff: StaffApi, email: string) =>
  rowsOf(await staff.get<{ results: Log[] }>(`/admin/makerspace/${staff.makerspaceId}/email-logs`)).filter((row) => row.to_email === email);

test("a changed 'request accepted' mail reaches the borrower; reset brings the old words back", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("email");
  const person = await newMember(staff, "Mail reader");
  const member = await makeReadyToBorrow(staff, person);
  const item = await newProduct(staff, "Mail item", 5);
  const subject = unique("Come and fetch it");
  const editor = "email-templates?template=hardware:requester:request_accepted";
  await page.setViewportSize(DESK);
  await staffConsole(page, editor);
  const since = new Date();
  try {
    await test.step("the wording is changed, looked at and saved; a broken field is refused", async () => {
      const field = page.getByLabel("Subject", { exact: true });
      await field.fill("{% if %}");
      await page.getByRole("button", { name: "Save", exact: true }).first().click();
      await expectPlainWords(alerts(page).or(page.getByText(/template|field/i).and(page.locator("[id$=error]"))).first());
      await field.fill(subject);
      await page.getByLabel("Plain text body").fill("Hello, your things are waiting.");
      await page.getByLabel("Use custom template").check();
      await page.getByRole("button", { name: "Preview", exact: true }).first().click();
      await expect(page.getByText(subject).first()).toBeVisible({ timeout: 15_000 });
      await page.getByRole("button", { name: "Save", exact: true }).first().click();
      await expect(page.getByText("Edited", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
    });
    await test.step("the borrower gets it, and the log shows it", async () => {
      await acceptedRequest(staff, member, unique("Mail loan"), item.id, 1);
      await expect.poll(() => mailCount(person.account.email, subject, since), { timeout: 30_000 }).toBe(1);
      await staffConsole(page, "email-log");
      await expect(page.getByText(subject).first()).toBeVisible({ timeout: 15_000 });
      expect((await logs(staff, person.account.email)).find((row) => row.subject === subject)?.status).toBe("sent");
    });
    await test.step("back to the built-in words", async () => {
      await staffConsole(page, editor);
      await moreAction(page, "Reset to built-in default");
      await page.getByRole("dialog", { name: "Reset email template?" }).getByRole("button", { name: "Reset template" }).click();
      await expect(page.getByRole("dialog")).toBeHidden({ timeout: 15_000 });
      // "Default" is also the name of a tab, so the mark that must go is what proves the reset.
      await expect(page.getByText("Edited", { exact: true })).toHaveCount(0, { timeout: 15_000 });
      await expect(page.getByLabel("Subject", { exact: true })).not.toHaveValue(subject);
      await acceptedRequest(staff, member, unique("Mail loan"), item.id, 1);
      await expect.poll(async () => (await logs(staff, person.account.email)).filter((row) => /request approved$/i.test(row.subject)).length, { timeout: 30_000 }).toBeGreaterThan(0);
      expect(mailCount(person.account.email, subject, since), "the changed words went out once only").toBe(1);
    });
    await test.step("email switched off: the loan goes on, the mail is skipped, a password reset still arrives", async () => {
      await withModuleOff(staff, "email", async () => {
        const purpose = unique("Silent loan");
        await submitRequest(member, purpose, [{ product_id: item.id, quantity: 1 }]);
        const row = (await findRequest(staff, "pending-requests", purpose))!;
        await staff.post(`/admin/requests/${row.id}/accept`, {});
        await expect.poll(async () => (await logs(staff, person.account.email)).some((entry) => entry.status === "skipped"), { timeout: 30_000 }).toBe(true);
        const answer = await request.post(apiUrl("/auth/forgot-password"), { data: { email: person.account.email, context: "person" } });
        expect(answer.ok(), await answer.text()).toBe(true);
        await expect.poll(() => mailCount(person.account.email, "Your password reset code", since), { timeout: 60_000 }).toBe(1);
      });
    });
  } finally {
    await staff.call("POST", `/admin/makerspace/${staff.makerspaceId}/email-templates/hardware/requester/request_accepted/reset`, {}, false);
  }
});

type Delivery = { headers: IncomingHttpHeaders; body: string };
const RECEIVER_PORT = Number(process.env.E2E_WEBHOOK_PORT ?? 5198);

test("an alert room gets a signed message; a new secret retires the old one; a broken room blocks nobody", async ({ page, request }) => {
  const receiver = backendSetting("WEBHOOK_TEST_RECEIVER");
  expect(receiver, `J28 needs the backend to accept one local webhook receiver: WEBHOOK_TEST_RECEIVER=http://host.docker.internal:${RECEIVER_PORT} (DEBUG only). `
    + "Without it a signed webhook can only be sent to a public address, which this test must not do.").toMatch(new RegExp(`^http://[^/]+:${RECEIVER_PORT}$`));
  const staff = await StaffApi.open(request);
  await staff.installModules("webhook", "notifications");
  const got: Delivery[] = [];
  let answerWith = 200;
  const server: Server = createServer((incoming, answer) => {
    let body = "";
    incoming.on("data", (chunk: Buffer) => { body += chunk.toString("utf8"); });
    incoming.on("end", () => { got.push({ headers: incoming.headers, body }); answer.writeHead(answerWith); answer.end(); });
  });
  await new Promise<void>((resolve, reject) => { server.once("error", reject); server.listen(RECEIVER_PORT, "0.0.0.0", resolve); });
  const signs = (delivery: Delivery, secret: string) => {
    const header = String(delivery.headers["x-spaceworks-signature"]);
    const stamp = header.match(/t=(\d+)/)![1];
    return header.split(",").includes(`v1=${createHmac("sha256", secret).update(`${stamp}.${delivery.body}`).digest("hex")}`);
  };
  const room = unique("Bench room");
  try {
    await page.setViewportSize(DESK);
    await staffConsole(page, "settings/notifications");
    await page.getByRole("button", { name: "Add a room" }).click();
    await page.getByRole("combobox", { name: "Channel", exact: true }).selectOption({ label: "Signed webhook" });
    await page.getByLabel("Room name").fill(room);
    await test.step("a private address is refused, without saving anything", async () => {
      for (const address of ["https://127.0.0.1/hook", "https://169.254.169.254/latest", "http://example.com/hook"]) {
        await page.getByLabel(/^Incoming webhook URL/).fill(address);
        const refused = page.waitForResponse((answer) => answer.request().method() === "POST" && /\/notification-destinations$/.test(new URL(answer.url()).pathname));
        await page.getByRole("button", { name: "Save room" }).click();
        expect((await refused).status(), address).toBe(400);
        await expect(page.getByText(/non-public address|https:\/\/ webhook URL/).first()).toBeVisible({ timeout: 15_000 });
      }
    });
    await page.getByLabel(/^Incoming webhook URL/).fill(`${receiver}/bench`);
    await page.getByRole("button", { name: "Save room" }).click();
    const secretBox = page.getByRole("region", { name: "New signing secret" });
    const first = (await secretBox.getByTestId("signing-secret").innerText()).trim();
    await secretBox.getByRole("button", { name: "I've saved it" }).click();
    await expect(ownText(page, first)).toHaveCount(0);

    const member = await makeReadyToBorrow(staff, await newMember(staff, "Webhook borrower"));
    const item = await newProduct(staff, "Webhook item", 5);
    const purpose = unique("Webhook loan");
    const about = () => got.filter((delivery) => String(delivery.headers["x-spaceworks-event"]).length > 0);
    await test.step("a request arrives signed, in plain JSON, with nothing to press", async () => {
      await submitRequest(member, purpose, [{ product_id: item.id, quantity: 1 }]);
      await expect.poll(() => about().length, { timeout: 30_000 }).toBeGreaterThan(0);
      const delivery = about().at(-1)!;
      expect(signs(delivery, first)).toBe(true);
      expect(signs(delivery, `${first}x`)).toBe(false);
      expect(JSON.parse(delivery.body)).toMatchObject({ makerspace_id: staff.makerspaceId });
      expect(delivery.body, "a message never carries a button that decides a request").not.toMatch(/inline_keyboard|callback_data|"actions"/);
    });
    await test.step("the secret is rotated now; the old one no longer fits", async () => {
      const before = got.length;
      await page.getByRole("button", { name: `Actions for ${room}` }).click();
      await page.getByRole("menuitem", { name: /^Rotate signing secret/ }).click();
      const form = page.getByRole("form", { name: `Rotate signing secret for ${room}` }).or(page.getByRole("region", { name: `Rotate signing secret for ${room}` })).first();
      await form.getByLabel("Keep the old secret working for (hours)").fill("0");
      await form.getByRole("button", { name: "Rotate secret" }).click();
      const second = (await page.getByTestId("signing-secret").innerText()).trim();
      expect(second).not.toBe(first);
      await submitRequest(member, unique("Webhook loan"), [{ product_id: item.id, quantity: 1 }]);
      await expect.poll(() => got.length, { timeout: 30_000 }).toBeGreaterThan(before);
      expect(signs(got.at(-1)!, second)).toBe(true);
      expect(signs(got.at(-1)!, first)).toBe(false);
    });
    await test.step("the room breaks: the request still goes through", async () => {
      answerWith = 500;
      const last = unique("Broken room loan");
      await submitRequest(member, last, [{ product_id: item.id, quantity: 1 }]);
      const row = (await findRequest(staff, "pending-requests", last))!;
      await staff.post(`/admin/requests/${row.id}/accept`, {});
      expect(await findRequest(staff, "accepted-requests", last)).toBeTruthy();
    });
  } finally {
    const rooms = await staff.get<{ id: number; label: string }[]>(`/admin/makerspace/${staff.makerspaceId}/notification-destinations`);
    for (const row of rooms.filter((entry) => entry.label === room)) await staff.call("DELETE", `/admin/makerspace/${staff.makerspaceId}/notification-destinations/${row.id}`, undefined, false);
    await new Promise<void>((resolve) => { server.close(() => resolve()); server.closeAllConnections(); });
  }
});

test("a chat channel that is not set up says so and sends nothing; its module off removes it", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("slack", "mattermost", "discord", "telegram");
  await page.setViewportSize(DESK);
  await staffConsole(page, "settings/channels");
  const channels = page.getByRole("list", { name: "Notification channels" });
  for (const name of ["Telegram", "Slack", "Mattermost", "Discord"]) {
    const entry = channels.getByRole("button", { name: new RegExp(`^${name}`) });
    await expect(entry, name).toBeVisible({ timeout: 15_000 });
    await expect(entry, `${name} is not set up by the seed`).toContainText(/On \(default\)|Not set up|Off/);
  }
  const slack = channels.getByRole("listitem").filter({ has: page.getByRole("button", { name: /^Slack/ }) });
  await slack.getByRole("button", { name: /^Slack/ }).click();
  await expect(slack.getByRole("button", { name: "Send test" })).toHaveCount(0);
  await slack.getByLabel(/^Use Slack/).check();
  await slack.getByLabel(/^Personal messages/).check();
  await slack.getByRole("button", { name: "Save Slack" }).click();
  await expect(slack.getByText(/^(Enter every required credential|Install the Slack app|Enter the .+) before turning on personal messages\./).first()).toBeVisible();
  await withModuleOff(staff, "slack", async () => {
    await page.reload();
    await expect(channels.getByRole("button", { name: /^Discord/ })).toBeVisible({ timeout: 15_000 });
    await expect(channels.getByRole("button", { name: /^Slack/ })).toHaveCount(0);
  });
});

test("staff whose browser refuses notifications are told how to allow them", async ({ page, request }) => {
  expect(backendSetting("WEB_PUSH_VAPID_PRIVATE_KEY") !== "", "J28 needs web push keys: WEB_PUSH_VAPID_PRIVATE_KEY and WEB_PUSH_VAPID_SUBJECT (see .env.example); a throwaway key is enough").toBe(true);
  const staff = await StaffApi.open(request);
  await staff.installModules("notifications");
  await staff.enableFeatures("notifications.web_push");
  await page.context().clearPermissions();
  await page.setViewportSize(PHONE);
  await staffConsole(page, "notifications");
  await expect(ownText(page, "Browser notifications: off")).toBeVisible({ timeout: 15_000 });
  const state = () => staff.get<{ subscribed_browsers: number }>(`/notifications/browser-alerts/${staff.makerspaceId}`);
  const before = (await state()).subscribed_browsers;
  await page.getByRole("button", { name: "Turn on" }).click();
  await expect(ownText(page, "Your browser blocked notifications. Allow them in its site settings to turn this on.")).toBeVisible({ timeout: 15_000 });
  expect((await state()).subscribed_browsers).toBe(before);
});
