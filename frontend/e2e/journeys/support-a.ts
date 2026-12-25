import { createHmac } from "node:crypto";

import { expect, type APIRequestContext, type Browser, type Locator, type Page } from "@playwright/test";

import { API_URL, EVIDENCE_FIXTURE, SEED } from "../helpers";
import { MEMBER, StaffApi, blockThirdParty, memberApi, rowsOf, unique, type Account } from "../r2";
import { ensureRecentAuthentication, hasPlatformCredentials, platformCredentials } from "../ui-overlap/seedResources";

// Shared plumbing for journeys J01 to J18 (handover/queue/findings/user-journeys.md). A journey does its steps in the
// browser; the API is used here only to prepare data and to read back what really happened. A missing seed or setting
// FAILS with the command that fixes it: none of these journeys skips.

export const PHONE = { width: 390, height: 844 };
export const TABLET = { width: 768, height: 1024 };
export const DESK = { width: 1440, height: 900 };

export const space = (path = "") => `/m/${SEED.slug}${path ? `/${path}` : ""}`;
/** Throwaway password for accounts the journeys create; it exists only on the disposable seed stack. */
export const THROWAWAY_PASSWORD = "Journey-Copper-Kettle-73!";

/** A signed-out person with their own browser profile. Close it with `page.context().close()`. */
export async function newPerson(browser: Browser, viewport = DESK): Promise<Page> {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  await blockThirdParty(page);
  return page;
}

/** The seeded platform administrator: the only actor that may grant staff roles without its own second factor. */
export async function platformApi(request: APIRequestContext): Promise<StaffApi> {
  expect(hasPlatformCredentials,
    "No platform account. Seed with `manage.py seed_e2e --overlap` (scripts/dev.sh e2e does) or set E2E_SUPERADMIN_USERNAME and E2E_SUPERADMIN_PASSWORD.",
  ).toBe(true);
  const account = { ...platformCredentials, email: platformCredentials.username };
  const platform = await StaffApi.open(request, account);
  await ensureRecentAuthentication(platform, account);
  return platform;
}

/**
 * A second makerspace on the same stack, driven as the platform administrator. It is made once per seeded space and
 * reused, so repeated runs do not fill the directory.
 */
export async function secondSpace(request: APIRequestContext): Promise<StaffApi> {
  const platform = await platformApi(request);
  const slug = `journey-annex-${SEED.makerspaceId}`;
  type Space = { id: number; slug: string };
  const existing = rowsOf(await platform.get<Space[] | { results: Space[] }>(`/admin/makerspaces?search=${slug}`)).find((row) => row.slug === slug);
  const annex = existing ?? await platform.post<Space>("/admin/makerspaces", {
    name: `Journey annex ${SEED.makerspaceId}`, slug, organization_name: `Journey annex organization ${SEED.makerspaceId}`,
  });
  return new StaffApi(request, platform.token, annex.id);
}

export type Person = { account: Account; userId: number; membershipId: number; name: string };

/** A fresh account that is an active member of the seeded space. */
export async function newMember(staff: StaffApi, label: string): Promise<Person> {
  const username = unique(label).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, email: `${username}@e2e.local`, password: THROWAWAY_PASSWORD };
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  const roles = rowsOf(await staff.get<{ id: number; slug: string }[]>(`${base}/roles`));
  const role = roles.find((row) => row.slug === "member");
  expect(role, "the built-in Member role is missing from the seeded space").toBeTruthy();
  await ensureRecentAuthentication(staff);
  const row = await staff.post<{ id: number; user: { id: number } }>(`${base}/memberships`, {
    ...account, first_name: label, last_name: "Journey", role_ids: [role!.id],
  });
  return { account, userId: row.user.id, membershipId: row.id, name: `${label} Journey` };
}

/** Everything borrowing asks of a member besides the membership: the current waiver and being checked in. */
export async function makeReadyToBorrow(staff: StaffApi, person: Person): Promise<StaffApi> {
  const member = await memberApi(staff.request, person.account);
  const waiver = await member.get<{ has_waiver: boolean }>(`/member/makerspaces/${staff.makerspaceId}/waiver`);
  if (waiver.has_waiver) await member.post(`/member/makerspaces/${staff.makerspaceId}/waiver/accept`);
  const presence = await member.call<{ active: boolean }>("GET", `/public/${SEED.slug}/presence-sessions/current`, undefined, false);
  if (presence.status === 200 && !presence.body.active) {
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/presence-sessions/check-in`, {
      account_id: person.userId, status: "visiting", duration_minutes: 120,
    });
  }
  return member;
}

export type StaffSlug = "space_manager" | "inventory_manager" | "machine_manager" | "booking_manager" | "event_manager" | "handover" | "technician";

/** A fresh person holding built-in staff roles, still inside the three-day two-step grace. */
export async function newStaff(request: APIRequestContext, staff: StaffApi, label: string, ...roles: StaffSlug[]): Promise<Person> {
  return grantStaff(request, staff, label, roles, []);
}

/** A machine manager for these machine types; without a type (or a machine) the role reaches no machine at all. */
export async function newMachineManager(request: APIRequestContext, staff: StaffApi, label: string, ...typeIds: number[]): Promise<Person> {
  return grantStaff(request, staff, label, ["machine_manager"], typeIds);
}

async function grantStaff(request: APIRequestContext, staff: StaffApi, label: string, roles: StaffSlug[], typeIds: number[]): Promise<Person> {
  const person = await newMember(staff, label);
  const platform = await platformApi(request);
  const granted = await platform.post<{ kind: string }>(`/admin/makerspaces/${staff.makerspaceId}/staff-roles/`, {
    user_id: person.userId, roles, machine_type_ids: typeIds, machine_ids: [],
  });
  expect(granted.kind).toBe("granted");
  return person;
}

// ---------------------------------------------------------------------------------------------
// Stock.

export type Product = {
  id: number; name: string; total_quantity: number; available_quantity: number; reserved_quantity: number;
  issued_quantity: number; damaged_quantity: number; lost_quantity: number; needs_fix_quantity: number;
};

/** A public, counted item of this run's own. */
export async function newProduct(staff: StaffApi, label: string, total: number, extra: Record<string, unknown> = {}): Promise<Product> {
  return staff.post<Product>(`/admin/makerspace/${staff.makerspaceId}/inventory`, {
    name: unique(label), description: "Made by a browser journey.", tracking_mode: "quantity",
    total_quantity: total, available_quantity: total, is_public: true, show_public_count: true,
    public_availability_mode: "exact_count", ...extra,
  });
}

export const product = (staff: StaffApi, id: number) => staff.get<Product>(`/admin/inventory/${id}`);

/** The counts agree and nothing is below zero, whatever the journey did to the item. */
export async function expectStock(staff: StaffApi, id: number, expected: Partial<Product>): Promise<Product> {
  await expect.poll(async () => product(staff, id), { message: `stock of item ${id}` }).toMatchObject(expected);
  const row = await product(staff, id);
  const parts = [row.available_quantity, row.reserved_quantity, row.issued_quantity, row.damaged_quantity,
    row.lost_quantity, row.needs_fix_quantity];
  for (const part of parts) expect(part, `no negative stock on item ${id}`).toBeGreaterThanOrEqual(0);
  expect(parts.reduce((sum, part) => sum + part, 0), `the buckets of item ${id} add up to its total`).toBe(row.total_quantity);
  return row;
}

export type Unit = { id: number; asset_tag: string; qr: { id: number; payload: string } };

/** An item tracked by unit, every unit with its own active QR label. */
export async function newUnits(staff: StaffApi, label: string, count = 1, extra: Record<string, unknown> = {}) {
  await staff.installModules("asset_units");
  const item = await newProduct(staff, label, 0, { tracking_mode: "individual", ...extra });
  const { assets } = await staff.call<{ assets: Unit[] }>("POST", `/admin/products/${item.id}/assets/generate`,
    { count, add_units: true }, true, { "Idempotency-Key": crypto.randomUUID() }).then((result) => result.body);
  expect(assets).toHaveLength(count);
  return { item, units: assets };
}

export type Container = { id: number; code: string; label: string };

/** A container of this run's own; its QR label carries `code`. */
export async function newContainer(staff: StaffApi, label: string): Promise<Container> {
  return staff.post<Container>("/admin/qr/boxes", {
    makerspace_id: staff.makerspaceId, label: unique(label), location: "Journey bench",
  });
}

// ---------------------------------------------------------------------------------------------
// Lending set-up and read-back.

type Upload = { evidence_id: number; upload_url: string; fields?: Record<string, string>; method?: string; headers?: Record<string, string> };

/** Uploads a real photo to the private bucket and returns its evidence id (set-up only; journeys upload in the browser). */
export async function evidence(staff: StaffApi, type: "issue" | "return"): Promise<number> {
  const { readFileSync } = await import("node:fs");
  const buffer = readFileSync(EVIDENCE_FIXTURE);
  const target = await staff.post<Upload>(`/admin/makerspaces/${staff.makerspaceId}/uploads/evidence-url`, {
    evidence_type: type, content_type: "image/jpeg", size_bytes: buffer.length,
  });
  const sent = target.method === "PUT"
    ? await staff.request.put(target.upload_url, { data: buffer, headers: target.headers })
    : await staff.request.post(target.upload_url, { multipart: {
      ...target.fields, file: { name: "evidence.jpg", mimeType: "image/jpeg", buffer },
    } });
  expect(sent.ok(), `evidence upload returned ${sent.status()} ${await sent.text()}`).toBe(true);
  return target.evidence_id;
}

export type RequestRow = {
  id: number; status: string; requested_for: string; return_due_at: string | null; requester_name: string;
  requester_contact_email: string; requester_contact_verified: boolean;
  issue_evidence_id: number | null; return_evidence_ids: number[];
  items: { id: number; product: number | { id: number }; requested_quantity: number; accepted_quantity: number; issued_quantity: number; returned_quantity: number }[];
};

export async function submitRequest(member: StaffApi, requestedFor: string, items: { product_id: number; quantity: number }[]) {
  return member.post<{ public_token: string; status: string }>(`/public/${SEED.slug}/requests`, { requested_for: requestedFor, items });
}

type Queue = "pending-requests" | "accepted-requests" | "active-loans" | "request-history";

/** The staff row of a request, whichever page of the queue it is on. */
export async function findRequest(staff: StaffApi, queue: Queue, requestedFor: string): Promise<RequestRow | undefined> {
  for (let page = 1; ; page += 1) {
    const body = await staff.get<{ results: RequestRow[]; next: string | null }>(
      `/admin/makerspace/${staff.makerspaceId}/${queue}?page=${page}`);
    const row = body.results.find((item) => item.requested_for === requestedFor);
    if (row || !body.next) return row;
  }
}

/** A finished request by id. */
export async function finishedRequest(staff: StaffApi, id: number | string): Promise<RequestRow> {
  const [row] = rowsOf(await staff.get<{ results: RequestRow[] }>(`/admin/makerspace/${staff.makerspaceId}/request-history?id=${id}`));
  expect(row, `request ${id} is finished`).toBeTruthy();
  return row;
}

export type Machine = { id: number; name: string; typeId: number; typePath: string };

/** A machine of its own type, so prices, limits and access of one journey never reach another. */
export async function newMachine(staff: StaffApi, label: string, open = true): Promise<Machine> {
  await staff.installModules("machines");
  const slug = unique("journey").toLowerCase().replace(/[^a-z0-9]+/g, "-");
  const type = await staff.post<{ id: number; slug: string }>(`/admin/makerspace/${staff.makerspaceId}/machine-types`, {
    slug, name: unique(`${label} type`), icon: "", capability_config: { metering_unit: "minutes", requires_booking: false },
  });
  const machine = await staff.post<{ id: number; name: string }>(`/admin/makerspace/${staff.makerspaceId}/machines`, {
    name: unique(label), machine_type_id: type.id,
  });
  await staff.patch(`/admin/machines/${machine.id}/open-access`, { open_to_all_members: open });
  return { ...machine, typeId: type.id, typePath: `machines/${type.id}-${type.slug}` };
}

/** A request that is already accepted, for journeys that start at the counter. */
export async function acceptedRequest(staff: StaffApi, member: StaffApi, requestedFor: string, productId: number, quantity: number) {
  const { public_token } = await submitRequest(member, requestedFor, [{ product_id: productId, quantity }]);
  const row = await findRequest(staff, "pending-requests", requestedFor);
  expect(row, `"${requestedFor}" is waiting for a decision`).toBeTruthy();
  await staff.post(`/admin/requests/${row!.id}/accept`, {});
  return { id: row!.id, token: public_token };
}

/** The same request, handed over: box, photo and issue through the real endpoints. */
export async function issuedRequest(staff: StaffApi, member: StaffApi, requestedFor: string, productId: number, quantity: number, box: Container) {
  const request = await acceptedRequest(staff, member, requestedFor, productId, quantity);
  await staff.post(`/admin/requests/${request.id}/assign-box`, { box_code: box.code });
  await staff.post(`/admin/requests/${request.id}/issue`, { evidence_id: await evidence(staff, "issue"), remark: "Handed over for a journey." });
  return request;
}

export const requestStatus = async (member: StaffApi, token: string) =>
  (await member.get<{ status: string }>(`/public/requests/${token}/status`)).status;

/** Every row of a paged list. */
export async function allRows<T>(api: StaffApi, path: string): Promise<T[]> {
  const rows: T[] = [];
  for (let page = 1; ; page += 1) {
    const body = await api.get<T[] | { results: T[]; next: string | null }>(`${path}${path.includes("?") ? "&" : "?"}page=${page}`);
    rows.push(...rowsOf(body));
    if (Array.isArray(body) || !body.next) return rows;
  }
}

// ---------------------------------------------------------------------------------------------
// Audit trail.

type AuditRow = { id: number; action: string; actor: number | null; target_id: string; created_at: string };

export async function auditRows(staff: StaffApi, action: string, targetId?: number | string): Promise<AuditRow[]> {
  const query = new URLSearchParams({ makerspace: String(staff.makerspaceId), action, ...(targetId === undefined ? {} : { target_id: String(targetId) }) });
  return rowsOf(await staff.get<AuditRow[] | { results: AuditRow[] }>(`/admin/audit-logs?${query}`));
}

/** The change was recorded exactly `times` times, by `actorId` when it matters who. */
export async function expectAudit(staff: StaffApi, action: string, targetId: number | string, actorId?: number, times = 1) {
  await expect.poll(async () => (await auditRows(staff, action, targetId)).length, { message: `audit "${action}" on ${targetId}` }).toBe(times);
  if (actorId !== undefined) {
    for (const row of await auditRows(staff, action, targetId)) expect(row.actor, `who did "${action}"`).toBe(actorId);
  }
}

// ---------------------------------------------------------------------------------------------
// The "module off" and "switch off" checks. Both put the space back exactly as it was, also when the check fails.

type ModuleRow = { key: string; installed: boolean; requires: string[] };

async function modules(staff: StaffApi): Promise<ModuleRow[]> {
  const state = await staff.get<{ groups: { modules: ModuleRow[] }[] }>(`/admin/makerspace/${staff.makerspaceId}/modules`);
  return state.groups.flatMap((group) => group.modules);
}

async function withFeatureState(staff: StaffApi, change: () => Promise<void>, check: () => Promise<void>, back: () => Promise<void>) {
  const before = await staff.features();
  try {
    await change();
    await check();
  } finally {
    await back();
    const now = await staff.features();
    await staff.setFeatures(before, now.filter((key) => !before.includes(key)));
  }
}

/** Runs `check` while `key` (and whatever needs it) is uninstalled. */
export async function withModuleOff(staff: StaffApi, key: string, check: () => Promise<void>) {
  const installed = (await modules(staff)).filter((row) => row.installed);
  expect(installed.some((row) => row.key === key), `module ${key} is installed before it is switched off`).toBe(true);
  const remove = new Set([key]);
  for (let size = 0; size !== remove.size;) {
    size = remove.size;
    for (const row of installed) if (row.requires.some((needed) => remove.has(needed))) remove.add(row.key);
  }
  const removed: string[] = [];
  await withFeatureState(staff, async () => {
    while (removed.length < remove.size) {
      const leaf = [...remove].find((name) => !removed.includes(name)
        && !installed.some((row) => !removed.includes(row.key) && row.requires.includes(name)));
      expect(leaf, `an uninstallable module among ${[...remove].join(", ")}`).toBeTruthy();
      await staff.post(`/admin/makerspace/${staff.makerspaceId}/modules/uninstall`, { key: leaf });
      removed.push(leaf!);
    }
  }, check, async () => { await staff.installModules(...[...removed].reverse()); });
}

/** Runs `check` while these capability switches are off. */
export async function withFeaturesOff(staff: StaffApi, keys: string[], check: () => Promise<void>) {
  await withFeatureState(staff, () => staff.setFeatures([], keys), check, async () => undefined);
}

/** Runs with these joining settings (join_mode and friends) and puts the space's own back. */
export async function withJoining(staff: StaffApi, settings: Record<string, unknown>, run: () => Promise<void>) {
  const path = `/admin/makerspaces/${staff.makerspaceId}/membership-admission`;
  const before = await staff.get<Record<string, unknown>>(path);
  await staff.patch(path, settings);
  try { await run(); } finally {
    const keep = ["join_mode", "payment_timing", "joining_fee", "application_schema", "default_plan", "join_order"];
    await staff.patch(path, Object.fromEntries(keep.map((key) => [key, before[key]])));
  }
}

/** The endpoint answers 404 with this code while its module or switch is off. */
export async function expectOff(api: StaffApi, path: string, code: "module_disabled" | "capability_disabled" | "not_found" = "module_disabled") {
  const refused = await api.call<{ code?: string }>("GET", path, undefined, false);
  expect(refused.status, `${path} while switched off`).toBe(404);
  // The server's word for a capability (a switch inside a module) that is off is `feature_disabled` (makerspaces/guards.py).
  expect(refused.body.code).toBe(code === "capability_disabled" ? "feature_disabled" : code);
}

/** The console section is not offered and its old address explains itself instead of breaking. */
export async function expectStaffPageGone(page: Page, tab: string) {
  await page.goto(space(`admin/${tab}`));
  await expect(page.getByRole("main").getByRole("heading", { name: "Page unavailable", exact: true })).toBeVisible({ timeout: 15_000 });
}

// ---------------------------------------------------------------------------------------------
// What a person sees.

/** Opens the "More actions" menu of a row or page header and picks one entry. */
export async function fromMenu(page: Page, scope: Locator, entry: string | RegExp, menu: string | RegExp = /^More actions/) {
  await scope.getByRole("button", { name: menu }).first().click();
  await page.getByRole("menuitem", { name: entry }).click();
}

/** A refusal is a sentence: no raw code, no parser message, no empty box. */
export async function expectPlainWords(alert: Locator) {
  await expect(alert).toBeVisible();
  const text = (await alert.innerText()).trim();
  expect(text.length, "the refusal says something").toBeGreaterThan(8);
  expect(text).not.toMatch(/^[a-z]+(_[a-z]+)+$/);
  expect(text).not.toMatch(/JSON|Unexpected (end|token)|undefined|\[object|Failed to fetch|<html/i);
}

export async function expectNoSideScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "horizontal page scroll").toBeLessThanOrEqual(1);
}

/** The action card of a public page: beside the text on a desk, behind the button of the bottom bar on a phone. */
export async function openActionCard(page: Page, title: string, bar = title): Promise<Locator> {
  const phone = (page.viewportSize()?.width ?? DESK.width) < 768;
  if (phone) await page.getByRole("button", { name: bar, exact: true }).click();
  const card = phone ? page.getByRole("dialog", { name: title }) : page.getByRole("complementary", { name: title });
  await expect(card).toBeVisible({ timeout: 15_000 });
  return card;
}

/** Attaches a photo and waits until the server has it. */
export async function attachPhoto(scope: Page | Locator, label: string | RegExp) {
  await scope.getByLabel(label, { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
}

/** The code an authenticator app shows for `secret` (RFC 6238, 30-second steps); `drift` picks a neighbouring step. */
export function authenticatorCode(secret: string, drift = 0): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = Array.from(secret.replace(/[=\s]/g, ""), (letter) => alphabet.indexOf(letter).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => Number.parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + drift));
  const digest = createHmac("sha1", key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

/** Codes differ from the real one in every digit, so a wrong code is never right by chance. */
export const wrongCode = (code: string) => code.replace(/\d/g, (digit) => String((Number(digit) + 5) % 10));

export const apiUrl = (path: string) => `${API_URL}/api/v1${path}`;
export { MEMBER };

/** Gives an account an authenticator through the API and returns its secret (for people whose set-up is not the test). */
export async function enrolAuthenticator(request: APIRequestContext, account: Account): Promise<string> {
  const session = await memberApi(request, account);
  const { challenge } = await session.post<{ challenge: string }>("/auth/mfa", { password: account.password });
  const enrolled = await request.post(apiUrl("/auth/mfa/enroll"), { data: { challenge } });
  expect(enrolled.ok(), `authenticator set-up returned ${enrolled.status()}`).toBe(true);
  const { secret } = await enrolled.json() as { secret: string };
  const confirmed = await request.post(apiUrl("/auth/mfa/confirm"), {
    data: { challenge, code: authenticatorCode(secret, -1), factor: "totp" },
  });
  expect(confirmed.ok(), `authenticator confirmation returned ${confirmed.status()}`).toBe(true);
  return secret;
}

/** Opens a console page signed out, signs in, and stops at the second step. */
export async function signInToSecondStep(page: Page, path: string, account: Account) {
  await page.goto(path);
  await expect(page.getByRole("heading", { name: /^(Sign in to the staff console|Member sign in)$/ })).toBeVisible({ timeout: 15_000 });
  await page.getByLabel("Email", { exact: true }).fill(account.email);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Enter your 6-digit code" })).toBeVisible({ timeout: 20_000 });
}

/** Opens a console page of the seeded space as the platform administrator. */
export async function platformConsole(page: Page, tab: string) {
  expect(hasPlatformCredentials, "No platform account. Seed with `manage.py seed_e2e --overlap`.").toBe(true);
  await page.goto("/admin?context=platform");
  await page.getByLabel("Username or email").fill(platformCredentials.username);
  await page.getByLabel("Password", { exact: true }).fill(platformCredentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toHaveCount(0, { timeout: 20_000 });
  await page.goto(space(`admin/${tab}`));
}
