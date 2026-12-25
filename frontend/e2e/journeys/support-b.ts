import { spawnSync } from "node:child_process";
import { createHmac, randomUUID } from "node:crypto";
import { createServer, type Server } from "node:http";

import { expect, type APIRequestContext, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { API_URL, SEED, ownText } from "../helpers";
import { BASE_URL, StaffApi, escapeRegExp, memberApi, memberArea, staffConsole, unique, type Account } from "../r2";
import { hasPlatformCredentials, platformCredentials } from "../ui-overlap/seedResources";
import { PHONE, THROWAWAY_PASSWORD, evidence, findRequest, newMember, newPerson, newStaff, platformApi, space, type Container, type Person } from "./support-a";

// Shared plumbing for journeys J19 to J35. General set-up helpers (people, stock, audit rows, switches off for a
// moment) are imported from support-a.ts by the specs; this file holds only what the later journeys add.

const LOCAL_HOSTS = ["localhost", "127.0.0.1", "[::1]"];
export const BACKEND_CONTAINER = process.env.E2E_BACKEND_CONTAINER ?? "spaceworks-backend";

/** Journeys that restore, purge or suspend call this first: they may never point at anything but a local stack. */
export function requireLocalStack() {
  for (const address of [API_URL, BASE_URL]) {
    const { hostname } = new URL(address);
    expect(LOCAL_HOSTS, `this journey destroys data and refuses to run against ${hostname}`).toContain(hostname);
  }
}

// ---------------------------------------------------------------------------------------------
// Areas & add-ons, used the way a Space Manager uses it.

export type Switch = { key: string; label: string };

/** Presses one switch on "Areas & add-ons", answers the confirmation, and waits for the server to have saved it. */
export async function pressSwitch(page: Page, { key, label }: Switch, on: boolean, slug = SEED.slug) {
  await page.goto(`/m/${slug}/admin/modules`);
  await page.getByLabel("Search areas and features").fill(key);
  const control = page.getByRole("switch", { name: label, exact: true }).first();
  await expect(control).toBeVisible({ timeout: 15_000 });
  await expect(control, `${label} starts ${on ? "off" : "on"}`).toBeChecked({ checked: !on });
  await control.click();
  const dialog = page.getByRole("dialog", { name: /^Switch o(n|ff) / });
  const saved = page.getByText(`${label} switched ${on ? "on" : "off"}.`).first();
  await expect(dialog.or(saved).first()).toBeVisible({ timeout: 15_000 });
  if (await dialog.isVisible()) {
    if (!on) await expect(ownText(dialog, /Nothing is deleted\./)).toBeVisible();
    await dialog.getByRole("button", { name: /^Switch (on|off|on both|all on)$/ }).click();
  }
  await expect(saved).toBeVisible({ timeout: 15_000 });
  await expect(control).toBeChecked({ checked: on });
}

// ---------------------------------------------------------------------------------------------
// The platform administrator and the showcase space.

export const PLATFORM: Account = { ...platformCredentials, email: platformCredentials.username };

/** Signs the seeded platform administrator in on the platform's own sign-in screen. */
export async function platformConsole(page: Page, path: string) {
  expect(hasPlatformCredentials,
    "No platform account. Seed with `manage.py seed_e2e --overlap` (scripts/dev.sh e2e does) or set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD.",
  ).toBe(true);
  await page.goto(`${path}${path.includes("?") ? "&" : "?"}context=platform`);
  const username = page.getByLabel("Username or email");
  const shell = page.locator("[data-app-shell]");
  await expect(username.or(shell).first()).toBeVisible({ timeout: 20_000 });
  if (await username.isVisible()) {
    await username.fill(PLATFORM.username);
    await page.getByLabel("Password", { exact: true }).fill(PLATFORM.password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
  }
  await expect(shell).toBeVisible({ timeout: 20_000 });
}

export const SHOWCASE = "tinkerspace";

/** An account of `seed_showcase`; fails with the command to run when the showcase was not seeded for this run. */
export function showcase(username: string): Account {
  const password = process.env.E2E_SHOWCASE_PASSWORD ?? "";
  expect(password, "Run `manage.py seed_showcase --reset --password <throwaway>` in the backend container and set E2E_SHOWCASE_PASSWORD to it.").not.toBe("");
  return { username, password, email: `${username.replace(/_/g, ".")}@example.org` };
}

/** "Confirm your identity", when the server asks for it before a sensitive change. `done` is what shows once it is through. */
export async function confirmIdentity(page: Page, account: Account, done: () => Promise<void>) {
  const dialog = page.getByRole("dialog", { name: "Confirm your identity" });
  await dialog.waitFor({ timeout: 5_000 }).catch(() => undefined);
  if (await dialog.isVisible()) {
    await dialog.getByLabel("Current password").fill(account.password);
    await dialog.getByRole("button", { name: "Verify identity" }).click();
    await expect(dialog).toBeHidden({ timeout: 15_000 });
  }
  await done();
}

/** The value of a Django setting on the running backend, or "" when that build does not know it. */
export function backendSetting(name: string): string {
  const run = spawnSync("docker", ["exec", BACKEND_CONTAINER, "python", "manage.py", "shell", "-c",
    `from django.conf import settings; print("E2E-SETTING=" + str(getattr(settings, "${name}", "")))`], { encoding: "utf8" });
  return run.stdout?.match(/E2E-SETTING=(.*)/)?.[1].trim() ?? "";
}

// ---------------------------------------------------------------------------------------------
// The payment provider's local stand-in.
//
// The project ships no stand-in, and the hosted checkout is created by the SERVER, so a browser spec cannot answer for
// the provider. The smallest one is this class plus ONE backend setting, read in `payments/providers/razorpay.py` in
// place of the constant API_ROOT and honoured only when DEBUG is on:
//     RAZORPAY_API_ROOT=http://host.docker.internal:5199/v1
// The stand-in speaks the four calls the backend makes (create, read and cancel a payment link; refund a payment), shows
// the hosted page in the browser, and delivers webhooks signed with the space's own test secret to the real endpoint.
// `start()` refuses to continue unless the running backend reports that setting, so no request can reach the provider.

const STANDIN_PORT = Number(process.env.E2E_PAYMENT_STANDIN_PORT ?? 5199);
const HOSTED = "https://checkout.standin.test";

/** Test values, the same ones r2-payment.spec.ts saves; no provider ever issued them. */
export const STANDIN_KEYS = {
  id: "rzp_test_E2EPlaceholder", secret: "e2e_placeholder_not_a_secret", webhook: "e2e-placeholder-webhook",
} as const;

type Link = { id: string; amount: number; currency: string; notes: Record<string, string>; callback_url: string; status: string; paymentId: string };
type Refund = { id: string; payment_id: string; amount: number; notes: Record<string, string> };

export class PaymentStandIn {
  readonly links = new Map<string, Link>();
  readonly refunds: Refund[] = [];
  private server?: Server;

  constructor(private readonly request: APIRequestContext) {}

  async start() {
    const root = backendSetting("RAZORPAY_API_ROOT");
    expect(root, "J19 needs the backend to talk to the local payment stand-in: set RAZORPAY_API_ROOT="
      + `http://host.docker.internal:${STANDIN_PORT}/v1 (see support-b.ts). Without it a checkout would call the real provider.`)
      .toMatch(new RegExp(`^http://(host\\.docker\\.internal|localhost|127\\.0\\.0\\.1|172\\.17\\.0\\.1):${STANDIN_PORT}/v1$`));
    this.server = createServer((incoming, answer) => {
      let raw = "";
      incoming.on("data", (chunk: Buffer) => { raw += chunk.toString(); });
      incoming.on("end", () => {
        const reply = this.answer(incoming.method ?? "", incoming.url ?? "", raw ? JSON.parse(raw) as Record<string, unknown> : {});
        answer.writeHead(reply ? 200 : 404, { "Content-Type": "application/json" });
        answer.end(JSON.stringify(reply ?? { error: { code: "BAD_REQUEST_ERROR", description: "Unknown to the stand-in." } }));
      });
    });
    await new Promise<void>((resolve, reject) => {
      this.server!.once("error", reject);
      this.server!.listen(STANDIN_PORT, "0.0.0.0", resolve);
    });
  }

  async stop() {
    if (this.server) await new Promise<void>((resolve) => { this.server!.close(() => resolve()); this.server!.closeAllConnections(); });
  }

  private answer(method: string, url: string, body: Record<string, unknown>): object | null {
    const path = url.split("?")[0].replace(/^\/v1/, "");
    if (method === "POST" && path === "/payment_links") {
      const id = `plink_${randomUUID().replace(/-/g, "").slice(0, 14)}`;
      const link: Link = { id, amount: Number(body.amount), currency: String(body.currency), notes: body.notes as Record<string, string>,
        callback_url: String(body.callback_url), status: "created", paymentId: `pay_${randomUUID().replace(/-/g, "").slice(0, 14)}` };
      this.links.set(id, link);
      return { ...link, short_url: `${HOSTED}/${id}` };
    }
    const [, id, action] = path.match(/^\/payment_links\/([^/]+)(?:\/(cancel))?$/) ?? [];
    const link = id ? this.links.get(id) : undefined;
    if (link) {
      if (action === "cancel" && link.status === "created") link.status = "cancelled";
      return link;
    }
    const paymentId = path.match(/^\/payments\/([^/]+)\/refund$/)?.[1];
    if (method === "POST" && paymentId) {
      const refund = { id: `rfnd_${randomUUID().replace(/-/g, "").slice(0, 14)}`, payment_id: paymentId,
        amount: Number(body.amount), notes: body.notes as Record<string, string> };
      this.refunds.push(refund);
      return { ...refund, status: "processed" };
    }
    return null;
  }

  /** The provider's hosted page, for one browser. Its buttons do what the provider's would: tell our server, then offer the way back. */
  async attach(context: BrowserContext) {
    await context.route(`${HOSTED}/**`, async (route) => {
      const [, id, action] = new URL(route.request().url()).pathname.split("/");
      const link = this.links.get(id)!;
      if (action === "paid") await this.pay(link);
      if (action === "failed") await this.fail(link);
      // The server builds the return address from its public address; this run may serve the same site on another port.
      const back = new URL(link.callback_url);
      const home = `${BASE_URL}${back.pathname}${back.search}`;
      const page = action === "paid" ? `<h1>Payment received</h1><a href="${home}">Return to the space</a>`
        : `<h1>Test checkout</h1><p>${(link.amount / 100).toFixed(2)} ${link.currency}</p>${action === "failed" ? "<p role='alert'>The card was declined.</p>" : ""}
           <a href="${HOSTED}/${id}/paid">Pay with the test card</a> <a href="${HOSTED}/${id}/failed">Pay with a card that is declined</a>`;
      await route.fulfill({ status: 200, contentType: "text/html", body: `<!doctype html><title>Test checkout</title>${page}` });
    });
  }

  /** The checkout a charge was sent to; `notes` carry the charge's id, as they do at the provider. */
  linkFor(paymentId: number): Link {
    const link = [...this.links.values()].reverse().find((row) => row.notes.payment_id === String(paymentId));
    expect(link, `the stand-in was asked for a checkout of charge ${paymentId}`).toBeTruthy();
    return link!;
  }

  private paidEvent(link: Link) {
    return { event: "payment_link.paid", payload: {
      payment_link: { entity: { id: link.id, amount: link.amount, currency: link.currency, notes: link.notes, status: "paid" } },
      payment: { entity: { id: link.paymentId, amount: link.amount, currency: link.currency, method: "card", notes: link.notes,
        status: "captured", card: { network: "Visa", last4: "1111" } } },
    } };
  }

  async pay(link: Link) {
    link.status = "paid";
    const sent = await this.deliver(this.paidEvent(link), `evt_${link.id}`);
    expect(sent.status(), await sent.text()).toBe(200);
  }

  /** The same delivery once more, byte for byte, as the provider does when it did not hear the answer. */
  async payAgain(link: Link) { return this.deliver(this.paidEvent(link), `evt_${link.id}`); }

  async forge(link: Link) { return this.deliver(this.paidEvent(link), `evt_forged_${link.id}`, "not-the-secret-of-this-space"); }

  private async fail(link: Link) {
    const sent = await this.deliver({ event: "payment.failed", payload: { payment: { entity: {
      id: `pay_failed_${link.id}`, amount: link.amount, currency: link.currency, status: "failed", method: "card", notes: link.notes,
      card: { network: "Visa", last4: "0002" } } }, payment_link: { entity: { id: link.id, notes: link.notes } } } }, `evt_failed_${randomUUID()}`);
    expect(sent.status(), await sent.text()).toBe(200);
  }

  private webhookPath = "";
  useWebhook(url: string) { this.webhookPath = new URL(url).pathname; }

  private deliver(event: object, eventId: string, secret: string = STANDIN_KEYS.webhook) {
    expect(this.webhookPath, "useWebhook() was called with the space's own webhook address").not.toBe("");
    const body = JSON.stringify(event);
    return this.request.post(`${API_URL}${this.webhookPath}`, { data: Buffer.from(body), headers: {
      "Content-Type": "application/json", "X-Razorpay-Event-Id": eventId,
      "X-Razorpay-Signature": createHmac("sha256", secret).update(body).digest("hex"),
    } });
  }
}

/** The staff table row of one charge. */
export const chargeRow = (page: Page, id: number) => page.getByRole("row").filter({ has: page.getByLabel(new RegExp(`, charge ${id}$`)) });

/** The member's row of a charge, by the exact label it carries. */
export const memberChargeRow = (page: Page, label: string) =>
  page.getByRole("main").getByRole("listitem").filter({ hasText: new RegExp(escapeRegExp(label)) });

export { space };

// ---------------------------------------------------------------------------------------------
// People and mail.

/** A fresh member whose email address is confirmed, as most mail (and several member rules) ask for. */
export async function verifiedMember(request: APIRequestContext, staff: StaffApi, label: string): Promise<Person & { api: StaffApi }> {
  const person = await newMember(staff, label);
  const api = await memberApi(request, person.account);
  const mail = watchConsoleMail(person.account.email, "Verify your email");
  await api.post("/auth/email-verification/resend", {});
  await api.post("/auth/email-verification/confirm", { code: await mail.code() });
  return { ...person, api };
}

/** The messages with this subject the stack printed for an address since `since`; needs the console mail backend. */
export function mailTexts(email: string, subject: string, since: Date): string[] {
  const containers = [BACKEND_CONTAINER, process.env.E2E_WORKER_CONTAINER ?? "spaceworks-worker"];
  const lines = containers.flatMap((container) => {
    const run = spawnSync("docker", ["logs", "--since", since.toISOString(), container], { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
    expect(run.status, `reading the log of ${container}`).toBe(0);
    return `${run.stdout}\n${run.stderr}`.replace(/\r\n/g, "\n").split(/^-{79}\s*$/m);
  });
  return lines.filter((message) => message.match(/^To:\s*(.+)$/m)?.[1].trim().toLowerCase() === email.toLowerCase()
    && message.match(/^Subject:\s*(.+)$/m)?.[1].trim() === subject);
}

/** The six digits a mail names inside a sentence ("Your code is 123456."). */
export async function codeIn(email: string, subject: string, since: Date): Promise<string> {
  let code = "";
  await expect.poll(() => { code = mailTexts(email, subject, since).at(-1)?.match(/ is (\d{6})\./)?.[1] ?? ""; return code; },
    { message: `the code of "${subject}" for ${email}`, timeout: 30_000 }).not.toBe("");
  return code;
}

export const mailCount = (email: string, subject: string, since: Date) => mailTexts(email, subject, since).length;

/** An event has to be over before feedback opens: waits for that moment itself, not for a guessed number of seconds. */
export async function waitUntilOver(endsAt: string) {
  await expect.poll(() => Date.now() > Date.parse(endsAt) + 1_000, { message: "the event is over", timeout: 180_000, intervals: [1_000] }).toBe(true);
}

/** Signs a member in on a page of their own. */
export async function memberPage(browser: Browser, person: Person, path: string, viewport = PHONE): Promise<Page> {
  const page = await newPerson(browser, viewport);
  await memberArea(page, path, person.account);
  return page;
}

/** Opens a record's "More actions" menu and picks one entry. A menu entry that asks first ends in "…". */
export async function moreAction(page: Page, name: string) {
  await page.getByRole("main").getByRole("button", { name: "More actions", exact: true }).first().click();
  await page.getByRole("menuitem", { name: new RegExp(`^${escapeRegExp(name)}…?$`) }).click();
}

/** Opens one section of a record page; its tab may carry a count ("Guests 4") and is a link or a tab. */
export async function openSection(page: Page, name: string) {
  const title = new RegExp(`^${escapeRegExp(name)}( \\d+)?$`);
  await page.getByRole("main").getByRole("tab", { name: title }).or(page.getByRole("main").getByRole("link", { name: title })).first().click();
}

/** A fresh account with a confirmed email address that belongs to no space yet. */
export async function newVisitorAccount(request: APIRequestContext, label: string): Promise<{ account: Account; api: StaffApi; name: string }> {
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, email: `${username}@e2e.local`, password: THROWAWAY_PASSWORD };
  const name = `${label} Journey`;
  const mail = watchConsoleMail(account.email, "Verify your email");
  const made = await request.post(`${API_URL}/api/v1/auth/member-sign-up`, { data: { display_name: name, email: account.email, password: account.password, handle: username } });
  expect(made.ok(), `sign-up answered ${made.status()} ${await made.text()}`).toBe(true);
  const api = await memberApi(request, account);
  await api.post("/auth/email-verification/confirm", { code: await mail.code() });
  return { account, api, name };
}

/** The code inside a guest pass. Only a wallet pass shows it to its holder today, so it is read from the running local backend. */
export function guestPassCode(passId: number): string {
  requireLocalStack();
  const run = spawnSync("docker", ["exec", BACKEND_CONTAINER, "python", "manage.py", "shell", "-c",
    `from apps.makerspaces.models import GuestPass; from apps.card_designs.wallet.guest import token_for; print("E2E-PASS=" + token_for(GuestPass.objects.get(pk=${Number(passId)})))`],
  { encoding: "utf8" });
  const code = run.stdout?.match(/E2E-PASS=(\S+)/)?.[1] ?? "";
  expect(code, `the code of guest pass ${passId}: ${run.stderr}`).toMatch(/^gp1\./);
  return code;
}

/** Opens one member of the roster in the staff console and picks an entry of the row's menu. */
export async function rosterAction(page: Page, person: Person, action: string) {
  await staffConsole(page, `members?q=${encodeURIComponent(person.account.username)}`);
  await page.getByRole("button", { name: /^Actions for / }).first().click();
  await page.getByRole("menuitem", { name: new RegExp(`^${escapeRegExp(action)}…?$`) }).click();
}

/** Brings a whole loan back in good order through the real return endpoint: box, photo and remark included. */
export async function bringBack(staff: StaffApi, requestedFor: string, box: Container) {
  const row = await findRequest(staff, "active-loans", requestedFor);
  expect(row, `"${requestedFor}" is out on loan`).toBeTruthy();
  await staff.post(`/admin/requests/${row!.id}/return`, {
    evidence_id: await evidence(staff, "return"), box_code: box.code, remark: "Back in good order.",
    resolutions: row!.items.map((item) => ({ item_id: item.id, returned: item.issued_quantity, damaged: 0, missing: 0 })),
  });
}

export type OwnSpace = { api: StaffApi; slug: string; name: string; manager: Person };

/** A makerspace of this run's own with its own Space Manager, for steps that must not touch the shared seeded space. */
export async function ownSpace(request: APIRequestContext, label: string): Promise<OwnSpace> {
  requireLocalStack();
  const platform = await platformApi(request);
  const name = unique(label);
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 45);
  const made = await platform.post<{ id: number; slug: string }>("/admin/makerspaces", { name, slug, organization_name: name });
  const api = new StaffApi(request, platform.token, made.id);
  await api.installModules("membership");
  const manager = await newStaff(request, api, "Manager", "space_manager");
  return { api, slug: made.slug, name, manager };
}
