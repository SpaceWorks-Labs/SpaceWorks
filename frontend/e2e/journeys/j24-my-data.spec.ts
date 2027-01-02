import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";
import { strFromU8, unzipSync } from "fflate";

import { ownText, API_URL, alerts } from "../helpers";
import { StaffApi, pendingEventCharge, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, finishedRequest, issuedRequest, makeReadyToBorrow,
  newContainer, newMember, newProduct, requestStatus, space, withFeaturesOff,
} from "./support-a";
import { bringBack, memberPage, requireLocalStack } from "./support-b";

// J24, my data and forget me. r3-data-export-erasure.spec.ts asks for an export and has an erasure refused or
// withdrawn; it never opens the file or goes through with an erasure, because it uses the shared seeded member.
// These people are made here and may disappear.

test.setTimeout(300_000);
test.beforeAll(() => { requireLocalStack(); });

test("a member downloads their own records, and only their own", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.self_export"]);
  const mine = await newMember(staff, "Selma");
  const other = await newMember(staff, "Oskar");
  const item = await newProduct(staff, "Export drill", 5);
  const box = await newContainer(staff, "Export box");
  const api = await makeReadyToBorrow(staff, mine);
  const otherApi = await makeReadyToBorrow(staff, other);
  const myLoan = unique("Selma project"), theirLoan = unique("Oskar secret project");
  await issuedRequest(staff, api, myLoan, item.id, 1, box);
  await issuedRequest(staff, otherApi, theirLoan, item.id, 1, await newContainer(staff, "Other box"));
  const { charge } = await pendingEventCharge(staff, api, "Export workshop");

  const phone = await memberPage(browser, mine, "account?section=data", PHONE);
  await phone.getByRole("button", { name: "Request data export" }).click();
  await expect(phone.getByText(/^Requested /).first()).toBeVisible({ timeout: 15_000 });
  const prepare = phone.getByRole("button", { name: "Prepare download link" });
  await expect.poll(async () => { await phone.reload(); await phone.getByText(/^Requested /).first().waitFor(); return prepare.count(); },
    { message: "the worker finished the export", timeout: 120_000, intervals: [3_000] }).toBe(1);
  await prepare.click();
  await expect(ownText(phone, /This link expires at /)).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(phone);
  const link = phone.getByRole("link", { name: "Download ZIP" });
  const url = (await link.getAttribute("href"))!;
  const [download] = await Promise.all([phone.waitForEvent("download"), link.click()]);
  const files = unzipSync(readFileSync(await download.path()));
  const text = Object.values(files).map((bytes) => strFromU8(bytes)).join("\n");
  const manifest = JSON.parse(strFromU8(files["manifest.json"])) as { subject_id: number; total_rows: number };
  expect(manifest.subject_id).toBe(mine.userId);
  expect(manifest.total_rows).toBeGreaterThan(0);
  expect(text).toContain(myLoan);
  expect(text).toContain(mine.account.email);
  expect(Object.keys(files).some((name) => /payment/.test(name) && strFromU8(files[name]).includes(String(charge.id))), "the charge is in the file").toBe(true);
  for (const secret of [theirLoan, other.account.email, "Oskar"]) expect(text, "nobody else's data").not.toContain(secret);

  await test.step("the link is short-lived and cannot be changed; another member and a second export the same day are refused", async () => {
    const parts = new URL(url);
    expect(Number(parts.searchParams.get("X-Amz-Expires")), "seconds the link works").toBeLessThanOrEqual(3_600);
    parts.searchParams.set("X-Amz-Expires", "604800");
    expect((await request.get(parts.toString())).status(), "a link made to last longer is refused").toBe(403);
    const [job] = rowsOf(await api.get<{ results: { id: string }[] }>(`/member/makerspaces/${staff.makerspaceId}/account/exports`));
    const peek = await otherApi.call("POST", `/member/makerspaces/${staff.makerspaceId}/account/exports/${job.id}/download`, {}, false);
    expect(peek.status).toBe(404);
    await phone.getByRole("button", { name: "Request data export" }).click();
    await expectPlainWords(alerts(phone).first());
  });

  await test.step("the switch off: no button, no route, and the old link's job is unreachable", async () => {
    await withFeaturesOff(staff, ["membership.self_export"], async () => {
      await expectOff(api, `/member/makerspaces/${staff.makerspaceId}/account/exports`, "capability_disabled");
      await phone.goto(space("member/account"));
      await expect(phone.getByRole("main").getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
      await phone.waitForLoadState("networkidle");
      await expect(phone.getByRole("button", { name: "Request data export" })).toHaveCount(0);
    });
  });
  await phone.close();
});

test("a space forgets a member: refused while a tool is out, then approved, with the loan history kept", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.erasure", "membership.records"]);
  const person = await newMember(staff, unique("Edda"));
  const api = await makeReadyToBorrow(staff, person);
  const item = await newProduct(staff, "Erasure drill", 1);
  const box = await newContainer(staff, "Erasure box");
  const purpose = unique("Edda loan");
  const loan = await issuedRequest(staff, api, purpose, item.id, 1, box);
  const phone = await memberPage(browser, person, "account?section=privacy", PHONE);
  await phone.getByLabel("Anything staff should know? (optional)").fill("Moving away");
  await phone.getByRole("button", { name: "Ask to erase my data" }).click();
  await expect(phone.getByRole("button", { name: "Withdraw" })).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(phone);

  await page.setViewportSize(DESK);
  await staffConsole(page, "members?section=tools");
  const row = page.locator("div").filter({ has: ownText(page, person.name) }).filter({ has: page.getByRole("button", { name: "Approve", exact: true }) }).last();
  const askToApprove = async () => {
    await row.getByRole("button", { name: "Approve" }).click();
    const sure = page.getByRole("dialog", { name: "Approve erasure request" });
    await expect(sure).toContainText("This cannot be undone.");
    return sure;
  };
  await test.step("with a tool still out the approval is refused and says what is open", async () => {
    const sure = await askToApprove();
    await expect(sure).toContainText("This person still has open business here:", { timeout: 15_000 });
    await expect(sure).toContainText("Tools or hardware not returned: 1");
    await expect(sure.getByRole("button", { name: "Approve and erase" })).toBeDisabled();
    const pending = rowsOf(await staff.get<{ results: { id: number; membership: number }[] }>(`/admin/makerspaces/${staff.makerspaceId}/erasure-requests?status=requested`));
    const asked = pending.find((entry) => entry.membership === person.membershipId)!;
    const forced = await staff.call<{ code?: string }>("POST", `/admin/erasure-requests/${asked.id}/approve`, { note: "" }, false);
    expect(forced.status, "the server refuses it too").toBe(409);
    expect(forced.body.code).toBe("erasure_blocked");
    expect((await staff.membershipOf(person.account)).status).toBe("active");
    await sure.getByRole("button", { name: "Cancel" }).click();
    await expect(sure).toBeHidden();
  });

  await bringBack(staff, purpose, box);
  expect(await requestStatus(api, loan.token)).toBe("returned");
  await test.step("with everything back it goes through once", async () => {
    const sure = await askToApprove();
    await expect(sure.getByRole("button", { name: "Approve and erase" }), "the list of open business is read again").toBeEnabled({ timeout: 15_000 });
    await sure.getByRole("button", { name: "Approve and erase" }).click();
    await expect(sure).toBeHidden({ timeout: 15_000 });
    await expect(row.getByRole("button", { name: "Approve" })).toHaveCount(0, { timeout: 15_000 });
  });
  const membership = await staff.membershipOf(person.account);
  expect(membership.status).toBe("revoked");
  expect((await finishedRequest(staff, loan.id)).id, "the loan record stays").toBe(loan.id);
  const requests = rowsOf(await staff.get<{ results: { id: number; membership: number; member_note: string }[] }>(`/admin/makerspaces/${staff.makerspaceId}/erasure-requests?status=approved`));
  const mine = requests.find((entry) => entry.membership === person.membershipId)!;
  expect(mine.member_note, "even the note is gone").toBe("");
  await expectAudit(staff, "membership.erasure_approved", mine.id);
  await phone.close();
});

test("the whole account: blocked while a tool is out, then deleted, and the person cannot sign in", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  const person = await newMember(staff, "Gustav");
  const api = await makeReadyToBorrow(staff, person);
  const item = await newProduct(staff, "Goodbye drill", 1);
  const box = await newContainer(staff, "Goodbye box");
  const lastLoan = unique("Last loan");
  const loan = await issuedRequest(staff, api, lastLoan, item.id, 1, box);
  const phone = await memberPage(browser, person, "account?section=deletion", PHONE);
  await expect(ownText(phone, "Resolve these items before deleting your account.")).toBeVisible({ timeout: 20_000 });
  await expect(phone.getByRole("link", { name: "View borrowed hardware" })).toBeVisible();
  await expect(phone.getByRole("button", { name: "Delete account permanently" })).toHaveCount(0);

  await bringBack(staff, lastLoan, box);
  await phone.getByRole("button", { name: "Refresh deletion check" }).click();
  const password = phone.getByLabel("Current password");
  const confirm = phone.getByLabel("Type DELETE to confirm");
  await expect(confirm).toBeVisible({ timeout: 15_000 });
  if (await password.isVisible()) {
    await password.fill(person.account.password);
    await phone.getByRole("button", { name: "Verify identity for deletion" }).click();
    await expect(ownText(phone, "Your recent sign-in is confirmed.")).toBeVisible({ timeout: 15_000 });
  }
  const button = phone.getByRole("button", { name: "Delete account permanently" });
  await confirm.fill("delete");
  await expect(button, "only the exact word counts").toBeDisabled();
  await confirm.fill("DELETE");
  await button.click();
  await expect(phone.getByRole("heading", { name: "Account deletion requested" })).toBeVisible({ timeout: 20_000 });

  const login = await request.post(`${API_URL}/api/v1/auth/login`, { data: { username: person.account.email, password: person.account.password } });
  expect(login.ok(), "the account no longer opens").toBe(false);
  expect((await finishedRequest(staff, loan.id)).id, "the loan stays in the history").toBe(loan.id);
  await phone.close();
});
