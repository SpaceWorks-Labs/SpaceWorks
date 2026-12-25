import { createHash, generateKeyPairSync, randomBytes, sign, type KeyObject } from "node:crypto";

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { API_URL, ownText } from "../helpers";
import { StaffApi, staffConsole, unique } from "../r2";
import { DESK, expectOff } from "./support-a";
import { ownSpace, pressSwitch, type OwnSpace } from "./support-b";

// J33, hardware, analytics and the phone apps. No real printer is needed: the test plays the device, with a key pair of
// its own and the published protocol (docs/device-protocol.md). A live Metabase or Grafana, and the apps themselves,
// need a pass of their own.

test.setTimeout(240_000);
test.use({ viewport: DESK });

const frame = (...fields: (string | Buffer)[]) => Buffer.concat(fields.flatMap((field) => {
  const bytes = Buffer.from(field as string);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(bytes.length);
  return [length, bytes];
}));
const sha256 = (value: Buffer) => createHash("sha256").update(value).digest("hex");
/** The raw 32 bytes of an Ed25519 public key are the end of its DER form. */
const rawKey = (key: KeyObject) => key.export({ type: "spki", format: "der" }).subarray(-32);

async function heartbeat(request: APIRequestContext, deviceId: string, version: number, key: KeyObject) {
  const target = "/api/v1/device/heartbeat";
  const body = Buffer.from("{}");
  const timestamp = String(Math.floor(Date.now() / 1000));
  const nonce = randomBytes(16).toString("base64url");
  const message = frame("spaceworks-device-request", "v1", "POST", target, timestamp, nonce, sha256(body));
  return request.post(`${API_URL}${target}`, { data: body, headers: {
    "Content-Type": "application/json", "X-Device-Id": deviceId, "X-Device-Key-Version": String(version),
    "X-Device-Signature-Version": "v1", "X-Device-Timestamp": timestamp, "X-Device-Nonce": nonce,
    "X-Device-Signature": sign(null, message, key).toString("base64"),
  } });
}

const gone = async (page: Page, own: OwnSpace, tab: string) => {
  await page.goto(`/m/${own.slug}/admin/${tab}`);
  await expect(page.getByRole("main").getByRole("heading", { name: "Page unavailable", exact: true })).toBeVisible({ timeout: 15_000 });
};

test("a device is added, enrolled with a one-time token, heard from, and revoked", async ({ page, request }) => {
  const own = await ownSpace(request, "Hardware");
  const name = unique("Bench printer");
  await staffConsole(page, "modules", own.manager.account, own.slug);
  await pressSwitch(page, { key: "devices", label: "Connected devices" }, true, own.slug);
  await page.goto(`/m/${own.slug}/admin/devices`);
  await expect(ownText(page, "No devices yet. Add your first device.")).toBeVisible({ timeout: 15_000 });

  const grant = { id: "", token: "" };
  await test.step("the token is shown once, and leaving without copying it warns", async () => {
    await page.getByRole("button", { name: "Add device", exact: true }).first().click();
    const form = page.getByRole("dialog", { name: "Add device" });
    await form.getByLabel("Device name").fill(name);
    await form.getByLabel("Device kind").selectOption({ label: "Printer" });
    await form.getByRole("button", { name: "Create device" }).click();
    const once = page.getByRole("dialog", { name: "One-time device enrollment" });
    await expect(ownText(once, "It won’t be shown again.")).toBeVisible({ timeout: 15_000 });
    grant.id = await once.getByLabel("Enrollment identifier").inputValue();
    grant.token = await once.getByLabel("Enrollment token").inputValue();
    expect(grant.token).not.toBe("");
    await page.keyboard.press("Escape");
    const leave = page.getByRole("dialog", { name: "Leave this task?" });
    await expect(ownText(leave, /This token cannot be shown again\./)).toBeVisible();
    await leave.getByRole("button", { name: "Keep working" }).click();
    await expect(once.getByLabel("Enrollment token")).toHaveValue(grant.token);
    await once.getByRole("button", { name: "I’ve copied it" }).click();
    await expect(once).toBeHidden();
    await expect(page.getByLabel("Enrollment token")).toHaveCount(0);
    await expect(ownText(page, grant.token)).toHaveCount(0);
  });

  const keys = generateKeyPairSync("ed25519");
  const publicKey = rawKey(keys.publicKey).toString("base64");
  const list = async () => (await own.api.get<{ results: { id: string; name: string; status: string; key_version: number }[] }>(
    `/admin/makerspace/${own.api.makerspaceId}/devices`)).results.find((row) => row.name === name)!;
  const device = await list();
  await test.step("the device proves its key; the token works once", async () => {
    const base = `${API_URL}/api/v1/device/enrollments/${grant.id}`;
    const stolen = await request.post(`${base}/challenge`, { data: { token: "not-the-token", public_key: publicKey } });
    expect(stolen.ok()).toBe(false);
    const asked = await request.post(`${base}/challenge`, { data: { token: grant.token, public_key: publicKey } });
    expect(asked.ok(), await asked.text()).toBe(true);
    const { challenge } = await asked.json() as { challenge: string };
    const message = frame("spaceworks-device-enrollment", "v1", grant.id, String(own.api.makerspaceId), device.id, "enroll",
      sha256(rawKey(keys.publicKey)), Buffer.from(challenge, "base64url"));
    const proof = { token: grant.token, public_key: publicKey, challenge, signature: sign(null, message, keys.privateKey).toString("base64") };
    const done = await request.post(`${base}/complete`, { data: proof });
    expect(done.ok(), await done.text()).toBe(true);
    expect((await request.post(`${base}/complete`, { data: proof })).ok(), "the same token again").toBe(false);
  });

  const version = (await list()).key_version;
  const drawer = page.getByRole("dialog", { name });
  await test.step("a signed heartbeat is accepted, one signed with another key is not, and staff see it online", async () => {
    const forged = await heartbeat(request, device.id, version, generateKeyPairSync("ed25519").privateKey);
    expect([401, 403]).toContain(forged.status());
    const heard = await heartbeat(request, device.id, version, keys.privateKey);
    expect(heard.ok(), await heard.text()).toBe(true);
    await page.reload();
    await expect(page.getByText(/Last seen/).first()).toBeVisible({ timeout: 15_000 });
    await expect(ownText(page, "Online", { exact: true })).toBeVisible();
  });

  await test.step("revoked: the next heartbeat is refused and the row says so", async () => {
    await page.getByRole("button", { name: new RegExp(name) }).first().click();
    await expect(ownText(drawer, /Fingerprint: [0-9a-f]{12}…/)).toBeVisible({ timeout: 15_000 });
    await drawer.getByRole("button", { name: /^Revoke device…?$/ }).click();
    const confirm = page.getByRole("dialog", { name: "Revoke device", exact: true });
    await expect(ownText(confirm, /immediately stops signed requests/)).toBeVisible();
    await confirm.getByRole("button", { name: /^(Confirm|Revoke device)$/ }).click();
    await expect.poll(async () => (await list()).status, { timeout: 15_000 }).toBe("revoked");
    expect([401, 403]).toContain((await heartbeat(request, device.id, version, keys.privateKey)).status());
    await expect(drawer.getByRole("button", { name: "Reactivate device" })).toBeVisible({ timeout: 15_000 });
  });

  await test.step("devices off: the page and the server's answer go", async () => {
    await pressSwitch(page, { key: "devices", label: "Connected devices" }, false, own.slug);
    await gone(page, own, "devices");
    await expectOff(await StaffApi.openFor(request, own.manager.account, own.slug), `/admin/makerspace/${own.api.makerspaceId}/devices`);
  });
});

test("analytics that is not connected says what to do, and goes when it is switched off", async ({ page, request }) => {
  const own = await ownSpace(request, "Numbers");
  await own.api.installModules("analytics");
  await staffConsole(page, "analytics", own.manager.account, own.slug);
  await expect(page.getByRole("heading", { name: "Analytics", level: 1 })).toBeVisible({ timeout: 15_000 });
  await expect(ownText(page, "Connect Metabase and list the dashboards to show here. Open Connection settings to start.")).toBeVisible();
  await page.getByRole("button", { name: "Connection settings", exact: true }).click();
  await expect(page.getByRole("button", { name: "Close connection settings" })).toHaveAttribute("aria-expanded", "true");
  await own.api.post(`/admin/makerspace/${own.api.makerspaceId}/modules/uninstall`, { key: "analytics" });
  await gone(page, own, "analytics");
  await expectOff(await StaffApi.openFor(request, own.manager.account, own.slug), `/admin/makerspaces/${own.api.makerspaceId}/grafana`);
});

test("the phone apps on or off change nothing for somebody working in a browser", async ({ page, request }) => {
  const own = await ownSpace(request, "Phones");
  await staffConsole(page, "members", own.manager.account, own.slug);
  const api = await StaffApi.openFor(request, own.manager.account, own.slug);
  const working = async () => {
    await page.goto(`/m/${own.slug}/admin/members`);
    await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toHaveCount(0);
    await expect(page.getByRole("main").getByText(own.manager.name).first()).toBeVisible({ timeout: 15_000 });
    expect((await api.call("GET", "/auth/me", undefined, false)).status).toBe(200);
  };
  await working();
  for (const on of [true, false]) {
    await pressSwitch(page, { key: "mobile", label: "Mobile apps" }, on, own.slug);
    await working();
  }
});
