import { createHmac, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

import { expect, test, type APIRequestContext } from "@playwright/test";
import { strFromU8, unzipSync } from "fflate";

import { API_URL, SEED, ownText } from "../helpers";
import { MANAGER, StaffApi, staffConsole, unique } from "../r2";
import { DESK, allRows, expectStaffPageGone, issuedRequest, makeReadyToBorrow, newContainer, newMember, newPerson, newProduct, newStaff, secondSpace } from "./support-a";
import { bringBack, confirmIdentity } from "./support-b";

// J30, what happened, a copy of the records, and keys for other programs. r3-edit-staff.spec.ts and
// r3-ux-a-account.spec.ts cover a person's own tokens; this is the space's own.

test.setTimeout(300_000);

test("the activity list tells the story of one loan, by person and by item", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "Trail");
  const member = await makeReadyToBorrow(staff, person);
  const item = await newProduct(staff, "Trail drill", 2);
  const box = await newContainer(staff, "Trail box");
  const purpose = unique("Trail loan");
  const loan = await issuedRequest(staff, member, purpose, item.id, 1, box);
  await bringBack(staff, purpose, box);
  await page.setViewportSize(DESK);
  await staffConsole(page, "audit");
  const table = page.getByRole("table");
  const filter = async (field: string, value: string) => {
    const button = page.getByRole("button", { name: /^Filters/ }).first();
    if (!await page.getByLabel(field, { exact: true }).isVisible()) await button.click();
    await page.getByLabel(field, { exact: true }).fill(value);
  };
  await test.step("by the loan: asked, accepted, issued, returned, each in words", async () => {
    await filter("Target ID", String(loan.id));
    await expect(table.getByRole("row").filter({ hasText: `:${loan.id}` }).first()).toBeVisible({ timeout: 15_000 });
    for (const words of [/accepted/i, /issued/i, /returned/i]) await expect(table.getByText(words).first(), String(words)).toBeVisible();
    await expect(table.getByText(/^request\.[a-z_]+$/), "no raw action codes").toHaveCount(0);
  });
  await test.step("by the person: only what they did", async () => {
    await filter("Target ID", "");
    await filter("Actor ID", String(person.userId));
    await expect(table.getByText(new RegExp(`${person.name}|${person.account.username}`)).first()).toBeVisible({ timeout: 15_000 });
    const rows = await allRows<{ actor: number | null }>(staff, `/admin/audit-logs?makerspace=${staff.makerspaceId}&actor=${person.userId}`);
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.every((row) => row.actor === person.userId), "the server gives this person's rows only").toBe(true);
    await expect(table.getByRole("row").filter({ hasText: /:\d+/ }).filter({ hasNotText: new RegExp(`${person.name}|${person.account.username}`) }),
      "nobody else's row is left").toHaveCount(0);
  });
  await test.step("an Inventory Manager has neither the export nor the keys, on screen or behind it", async () => {
    const helper = await newStaff(request, staff, "Ivan", "inventory_manager");
    const desk = await newPerson(browser, DESK);
    await staffConsole(desk, "", helper.account);
    for (const tab of ["data-export", "api-access"]) await expectStaffPageGone(desk, tab);
    const api = await StaffApi.openFor(request, helper.account, SEED.slug);
    for (const path of ["data-exports", "api-clients"]) {
      expect((await api.call("GET", `/admin/makerspace/${staff.makerspaceId}/${path}`, undefined, false)).status, path).toBe(403);
    }
    await desk.context().close();
  });
});

test("the space's records are exported, opened, and hold this space only", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const mine = await newProduct(staff, "Exported vice", 1);
  const annex = await secondSpace(request);
  const theirs = await newProduct(annex, "Somebody else's vice", 1);
  await page.setViewportSize(DESK);
  await staffConsole(page, "data-export");
  // An earlier export of the same space may still be ready: this one is followed by its own number.
  const requested = page.waitForResponse((answer) => answer.request().method() === "POST" && answer.url().endsWith("/data-exports"));
  await page.getByRole("button", { name: "Request export" }).click();
  const newest = (await (await requested).json() as { id: string }).id;
  const jobs = () => staff.get<{ id: string; status: string }[]>(`/admin/makerspace/${staff.makerspaceId}/data-exports`);
  await expect.poll(async () => (await jobs()).find((job) => job.id === newest)?.status, { message: "the worker finished the export", timeout: 180_000, intervals: [2_000] }).toBe("available");
  expect((await jobs())[0].id, "the newest export stands first").toBe(newest);
  await page.reload();
  const download = page.getByRole("button", { name: "Download", exact: true }).first();
  await expect(download).toBeVisible({ timeout: 15_000 });
  const saving = page.waitForEvent("download");
  await download.click();
  const file = await saving;
  const files = unzipSync(readFileSync((await file.path())!));
  const everything = Object.values(files).map((content) => strFromU8(content)).join("\n");
  expect(everything).toContain(mine.name);
  expect(everything, "nothing of another space").not.toContain(theirs.name);
  expect(everything, "no password hashes").not.toMatch(/pbkdf2_sha256\$|argon2\$/);
  const { url } = await staff.post<{ url: string }>(`/admin/makerspace/${staff.makerspaceId}/data-exports/${newest}/download-url`);
  const address = new URL(url, API_URL);
  const broken = address.toString().replace(/([^/?]{6})(\/?)$/, (_all, tail: string, slash: string) => `${tail.split("").reverse().join("")}x${slash}`);
  expect((await request.get(address.toString())).status()).toBe(200);
  expect((await request.get(broken)).status(), "a changed link opens nothing").toBeGreaterThanOrEqual(400);
  const other = await annex.call("POST", `/admin/makerspace/${annex.makerspaceId}/data-exports/${newest}/download-url`, {}, false);
  expect(other.status, "not through another space either").toBe(404);
});

/** One signed call, the way a program makes it (docs/api-client-protocol.md). The nonce makes a bad signature fail. */
async function signed(request: APIRequestContext, client: { id: string; secret: string }, path: string) {
  const stamp = String(Math.floor(Date.now() / 1000));
  const nonce = randomUUID();
  const signature = createHmac("sha256", client.secret).update(["GET", path, stamp, nonce, ""].join("\n")).digest("hex");
  return (await request.get(`${API_URL}${path}`, { headers: { "X-Client-Id": client.id, "X-Timestamp": stamp, "X-Nonce": nonce, "X-Signature": signature } })).status();
}

test("a program gets a key for one thing; the key is changed, then stopped", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const label = unique("Catalogue reader");
  const catalogue = `/api/v1/public/${SEED.slug}/inventory/`;
  await page.setViewportSize(DESK);
  await staffConsole(page, "api-access");
  await page.getByLabel("Client label").fill(label);
  await page.getByRole("radio", { name: /^Our own system/ }).check();
  await page.getByLabel("Allowed browser origins").fill("https://lab.example.com");
  const create = page.getByRole("button", { name: "Create API client" });
  await expect(create, "a key without any right is not made").toBeDisabled();
  await page.getByRole("group", { name: "API client scopes" }).getByRole("checkbox", { name: /public:catalogue:read/ }).check();
  await create.click();
  await confirmIdentity(page, MANAGER, async () => { await expect(ownText(page, "Copy the secret now.")).toBeVisible({ timeout: 15_000 }); });
  const secretText = page.locator("p").filter({ hasText: /^[A-Za-z0-9_\-+/=]{24,}$/ }).first();
  const first = (await secretText.innerText()).trim();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(ownText(page, first)).toHaveCount(0);
  await page.reload();
  await expect(page.getByText(label).first()).toBeVisible({ timeout: 15_000 });
  await expect(ownText(page, first), "never shown again").toHaveCount(0);
  type Client = { id: number; label: string; client_id: string };
  const client = (await allRows<Client>(staff, `/admin/makerspace/${staff.makerspaceId}/api-clients`)).find((row) => row.label === label)!;
  try {
    const key = { id: client.client_id, secret: first };
    expect(await signed(request, key, catalogue)).toBe(200);
    expect(await signed(request, key, `/api/v1/public/${SEED.slug}/stats/`), "stats were not granted").toBe(401);
    expect(await signed(request, key, "/api/v1/public/no-such-space/inventory/"), "nor any other space").not.toBe(200);
    expect(await signed(request, { ...key, secret: `${first}x` }, catalogue)).toBe(401);

    const menu = async (entry: RegExp) => {
      await page.getByRole("button", { name: `Actions for ${label}` }).click();
      await page.getByRole("menuitem", { name: entry }).click();
    };
    await menu(/^Rotate secret/);
    await page.getByRole("dialog", { name: "Rotate client secret?" }).getByRole("button", { name: "Rotate secret" }).click();
    let second = "";
    await confirmIdentity(page, MANAGER, async () => {
      const shown = page.getByRole("dialog", { name: "New client secret" });
      await expect(shown).toBeVisible({ timeout: 15_000 });
      second = (await shown.locator("p").filter({ hasText: /^[A-Za-z0-9_\-+/=]{24,}$/ }).first().innerText()).trim();
      await shown.getByRole("button", { name: "Done" }).click();
    });
    expect(second).not.toBe(first);
    expect(await signed(request, { ...key, secret: second }, catalogue)).toBe(200);
    expect(await signed(request, key, catalogue), "the old one works for 24 more hours, as the dialog says").toBe(200);

    await menu(/^Revoke/);
    await page.getByRole("dialog", { name: "Revoke API client?" }).getByRole("button", { name: "Revoke" }).click();
    await expect.poll(async () => [await signed(request, { ...key, secret: second }, catalogue), await signed(request, key, catalogue)], { timeout: 15_000 }).toEqual([401, 401]);
  } finally { await staff.call("DELETE", `/admin/api-clients/${client.id}`, undefined, false); }
});
