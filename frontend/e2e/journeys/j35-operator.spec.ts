import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { memberApi, memberArea, rowsOf, staffConsole, uiSignIn, unique } from "../r2";
import { DESK, PHONE, auditRows, expectNoSideScroll, expectPlainWords, newMember, newPerson, newProduct, platformApi } from "./support-a";
import { PLATFORM, codeIn, confirmIdentity, newVisitorAccount, ownSpace, platformConsole, requireLocalStack } from "./support-b";
import { ownText } from "../helpers";

// J35, the platform operator's bad day. Every step works on spaces this file makes itself and refuses to run against
// anything but a local stack. A whole-platform restore replaces EVERY space's data, so this file goes only as far as its
// last question and cancels: the restore itself, a damaged archive, a wrong key and the move to a second server need a
// disposable stack of their own.

test.use({ viewport: DESK });
test.beforeEach(() => { requireLocalStack(); });
const card = (page: Page, name: string) => page.getByRole("article").filter({ has: page.getByRole("heading", { name, exact: true }) });

test("a space reaches its limit, is paused with a reason, and is opened again", async ({ page, request, browser }) => {
  test.setTimeout(240_000);
  const own = await ownSpace(request, "Paused");
  await own.api.installModules("public_inventory");
  const member = await newMember(own.api, "Mira");
  await newProduct(own.api, "First", 1);

  await test.step("one item allowed: the second is refused with a sentence, not a code", async () => {
    await platformConsole(page, `/admin/platform-limits/${own.api.makerspaceId}`);
    await page.getByLabel("Limit for this space: Products").fill("1");
    await page.getByRole("button", { name: "Save limits" }).click();
    await confirmIdentity(page, PLATFORM, async () => {
      const save = page.getByRole("button", { name: "Save limits" });
      if (await save.isEnabled()) await save.click();
      await expect(page.getByLabel("Limit for this space: Products")).toHaveValue("1");
      await expect(save).toBeDisabled({ timeout: 15_000 });
    });
    const manager = await newPerson(browser, DESK);
    await staffConsole(manager, "inventory", own.manager.account, own.slug);
    const add = manager.getByRole("button", { name: "Add item", exact: true });
    await add.first().click();
    const second = unique("Second");
    await manager.getByLabel("Name", { exact: true }).fill(second);
    await manager.getByLabel("Total quantity").fill("1");
    await manager.getByLabel("Available quantity").fill("1");
    await add.last().click();
    const refusal = manager.getByRole("alert").filter({ hasText: /limit/i }).first();
    await expect(refusal).toBeVisible({ timeout: 15_000 });
    await expectPlainWords(refusal);
    const items = rowsOf(await own.api.get<{ results: { name: string }[] }>(`/admin/makerspace/${own.api.makerspaceId}/inventory`));
    expect(items.map((row) => row.name)).not.toContain(second);
    await manager.context().close();
  });

  const secret = `Unpaid since spring ${Date.now()}`;
  await test.step("suspended with a reason: member and staff see that it is paused, and not why", async () => {
    await platformConsole(page, "/admin/platform-spaces");
    await page.getByLabel("Search spaces").fill(own.name);
    await card(page, own.name).getByRole("button", { name: "Manage" }).click();
    await page.getByRole("menuitem", { name: /^Suspend…?$/ }).click();
    const dialog = page.getByRole("dialog", { name: "Suspend this space" });
    const confirm = dialog.getByRole("button", { name: "Suspend space" });
    await dialog.getByLabel("Reason").fill("too short");
    await expect(confirm).toBeDisabled();
    await dialog.getByLabel("Reason").fill(secret);
    await confirm.click();
    await confirmIdentity(page, PLATFORM, async () => {
      if (await dialog.isVisible() && await confirm.isEnabled()) await confirm.click();
      await expect(card(page, own.name).getByText(`Suspended: ${secret}`)).toBeVisible({ timeout: 20_000 });
    });
    for (const [account, path, viewport] of [[member.account, `/m/${own.slug}/member`, PHONE], [own.manager.account, `/m/${own.slug}/admin`, DESK]] as const) {
      const person = await newPerson(browser, viewport);
      const paused = person.getByRole("heading", { name: "This space is paused" });
      await uiSignIn(person, account, path, paused);
      await expect(paused).toBeVisible();
      await expect(ownText(person, secret)).toHaveCount(0);
      await expectNoSideScroll(person);
      await person.context().close();
    }
  });

  await test.step("unblocked: it works again and both decisions are in the log", async () => {
    await card(page, own.name).getByRole("button", { name: "Manage" }).click();
    await page.getByRole("menuitem", { name: /^Unblock…?$/ }).click();
    const unblock = page.getByRole("dialog", { name: "Unblock this space" });
    await unblock.getByRole("button", { name: "Unblock space" }).click();
    await confirmIdentity(page, PLATFORM, async () => {
      // The list behind an open dialog is hidden from roles, so the reason would seem gone already.
      if (await unblock.isVisible() && await unblock.getByRole("button", { name: "Unblock space" }).isEnabled()) await unblock.getByRole("button", { name: "Unblock space" }).click();
      await expect(unblock).toBeHidden({ timeout: 20_000 });
      await expect(card(page, own.name)).toBeVisible();
      await expect(card(page, own.name).getByText(`Suspended: ${secret}`)).toHaveCount(0, { timeout: 20_000 });
    });
    const person = await newPerson(browser, PHONE);
    await memberArea(person, "", member.account, own.slug);
    await expect(person.getByRole("heading", { name: "This space is paused" })).toHaveCount(0);
    const log = await own.api.get<{ results: { action: string }[] }>(`/admin/audit-logs?makerspace=${own.api.makerspaceId}`);
    expect(log.results.filter((row) => /suspend/.test(row.action)).length).toBeGreaterThanOrEqual(2);
  });
});

test("somebody asks to host a space, is asked for a change, answers, and becomes its manager", async ({ page, request, browser }) => {
  test.setTimeout(300_000);
  const platform = await platformApi(request);
  type Hosting = { enabled: boolean; applications_open: boolean; forced_by_environment: boolean; applications_forced_by_environment: boolean };
  const before = await platform.get<Hosting>("/admin/platform/hosting-switch");
  if (!before.enabled || !before.applications_open) {
    expect((!before.enabled && before.forced_by_environment) || (!before.applications_open && before.applications_forced_by_environment),
      "this server's settings hold hosting off: clear MANAGED_PLANS_ENABLED and HOSTING_APPLICATIONS_OPEN on the test stack").toBe(false);
    await platform.put("/admin/platform/hosting-switch", { enabled: true, applications_open: true });
  }
  const applicant = await newVisitorAccount(request, "Hari");
  const name = unique("Harbour lab");
  const visitor = await newPerson(browser, PHONE);
  let link = "";
  try {
    await test.step("the visitor sends the form and confirms from the mail", async () => {
      const mail = watchConsoleMail(applicant.account.email, "Confirm your Space Works hosting request");
      await visitor.goto("/hosting");
      await visitor.getByLabel("Your name").fill(applicant.name);
      await visitor.getByLabel("Email", { exact: true }).fill(applicant.account.email);
      const kind = visitor.getByRole("radio", { name: /^A makerspace/ });
      if (await kind.isVisible()) await kind.click();
      await visitor.getByLabel("Makerspace name").fill(name);
      await visitor.getByLabel("Location").fill("Kochi, India");
      await visitor.getByLabel("About your space").fill("Boats, wood and a small electronics bench for the harbour.");
      await expectNoSideScroll(visitor);
      await visitor.getByRole("button", { name: "Send request" }).click();
      await expect(ownText(visitor, "Check your email to confirm your request.")).toBeVisible({ timeout: 15_000 });
      link = await mail.link("/hosting/request");
      await visitor.goto(link);
      await expect(visitor.getByRole("heading", { name })).toBeVisible({ timeout: 15_000 });
      await expect(ownText(visitor, "Your email is confirmed and your request is waiting for review.")).toBeVisible();
    });

    const drawer = page.getByRole("dialog", { name });
    const openRequest = async (status: string) => {
      await page.goto("/admin/platform-spaces?context=platform");
      await page.getByRole("combobox", { name: "Status", exact: true }).selectOption({ label: status });
      await page.getByLabel("Search by applicant, email or space name").fill(name);
      await page.getByRole("button", { name: new RegExp(name) }).first().click();
      await expect(drawer).toBeVisible({ timeout: 15_000 });
    };
    await test.step("the platform asks for a change; the visitor makes it", async () => {
      await platformConsole(page, "/admin/platform-spaces");
      await openRequest("Submitted");
      await drawer.getByRole("button", { name: "Request changes…" }).click();
      const ask = page.getByRole("dialog", { name: "Request changes" });
      await ask.getByLabel("What should the applicant change?").fill("Please say which building it is in.");
      const mail = watchConsoleMail(applicant.account.email, "Changes requested on your hosting request");
      await ask.getByRole("button", { name: "Send request" }).click();
      await confirmIdentity(page, PLATFORM, async () => { await expect(drawer.getByText("Changes requested").first()).toBeVisible({ timeout: 20_000 }); });
      await visitor.goto("/about");
      await visitor.goto(await mail.link("/hosting/request"));
      await expect(ownText(visitor, "What to change: Please say which building it is in.")).toBeVisible({ timeout: 15_000 });
      await visitor.getByRole("button", { name: "Update and resubmit" }).click();
      await visitor.getByLabel("Location").fill("Old customs house, Kochi");
      await visitor.getByRole("button", { name: "Review changes" }).click();
      await visitor.getByRole("button", { name: "Send for review" }).click();
      await expect(visitor.getByRole("heading", { name: "Sent back for review" })).toBeVisible({ timeout: 15_000 });
    });

    await test.step("approved: the space exists and the applicant is its Space Manager", async () => {
      await openRequest("Submitted");
      await expect(drawer.getByText("Old customs house, Kochi").first()).toBeVisible();
      const asked = new Date();
      const invitation = watchConsoleMail(applicant.account.email, `Staff invitation to ${name}`);
      await drawer.getByRole("button", { name: "Approve…" }).click();
      const approve = page.getByRole("dialog", { name: "Approve and create the space" });
      await approve.getByRole("button", { name: "Approve", exact: true }).click();
      await confirmIdentity(page, PLATFORM, async () => { await expect(drawer.getByText("Accepted").first()).toBeVisible({ timeout: 30_000 }); });
      const made = rowsOf(await platform.get<{ results: { id: number; name: string; slug: string }[] }>(
        `/admin/makerspaces?search=${encodeURIComponent(name)}`)).filter((row) => row.name === name);
      expect(made).toHaveLength(1);
      const accept = await newPerson(browser, DESK);
      const send = accept.getByRole("button", { name: "Email me a code" });
      await uiSignIn(accept, applicant.account, await invitation.link("/staff-invitations/accept"), send);
      await send.click();
      await accept.getByLabel("6-digit code").fill(await codeIn(applicant.account.email, `Your code to accept a staff role at ${name}`, asked));
      await accept.getByRole("button", { name: "Accept invitation" }).click();
      await expect(accept.getByRole("heading", { name: "You're on the team" })).toBeVisible({ timeout: 15_000 });
      const me = await memberApi(request, applicant.account, made[0].id);
      expect((await me.call("GET", `/admin/makerspace/${made[0].id}/setup-state`, undefined, false)).status).toBe(200);
    });
  } finally {
    if (!before.enabled || !before.applications_open) {
      const back = await platformApi(request);
      await back.put("/admin/platform/hosting-switch", {
        ...(before.forced_by_environment ? {} : { enabled: before.enabled }),
        ...(before.applications_forced_by_environment ? {} : { applications_open: before.applications_open }),
      });
    }
  }
  await visitor.goto("/about");
  await visitor.goto(link);
  await expect(visitor.getByRole("heading", { name: "Request unavailable" }).or(ownText(visitor, /^Accepted/)).first(), "the old link shows no open request").toBeVisible({ timeout: 15_000 });
});

test("one space is brought back to its restore point; the space next to it does not move", async ({ page, request }) => {
  test.setTimeout(900_000);
  const own = await ownSpace(request, "Restored");
  const next = await ownSpace(request, "Untouched");
  for (const space of [own, next]) await space.api.installModules("public_inventory");
  const kept = await newProduct(own.api, "Original", 3);
  await platformConsole(page, "/admin/platform-data");
  await page.getByRole("combobox", { name: "Scope", exact: true }).selectOption({ label: `One space: ${own.name}` });
  const points = page.getByRole("list", { name: "Restore points" }).getByRole("listitem");

  await test.step("back up now", async () => {
    await page.getByRole("button", { name: "Back up now", exact: true }).click();
    await expect(points.getByRole("button", { name: "Restore…" }).or(points.getByText("Not restorable here")).first()).toBeVisible({ timeout: 300_000 });
    await expect(points.getByText("Not restorable here"),
      "this server has no restore key: set TENANT_MIGRATION_AGE_RECIPIENT and TENANT_MIGRATION_AGE_IDENTITY_FILE to a throwaway pair on the test stack").toHaveCount(0);
  });

  await own.api.patch(`/admin/inventory/${kept.id}`, { name: "Renamed by mistake" });
  const extra = await newProduct(own.api, "Made after the backup", 1);
  const neighbour = await newProduct(next.api, "Made after the backup next door", 1);

  await test.step("the preview says what goes; the wrong name does not start it", async () => {
    await points.getByRole("button", { name: "Restore…" }).first().click();
    const flow = page.getByRole("dialog", { name: `Restore ${own.name}` });
    await confirmIdentity(page, PLATFORM, async () => { await expect(ownText(flow, /^Restore point taken /)).toBeVisible({ timeout: 180_000 }); });
    const typed = flow.getByLabel(`Type ${own.slug} to confirm`);
    const go = flow.getByRole("button", { name: "Restore this space" });
    await typed.fill(next.slug);
    await expect(go).toBeDisabled();
    const [running] = await own.api.get<{ id: string; stage: string; archive?: string }[]>(`/admin/makerspace/${own.api.makerspaceId}/restores`);
    const [backup] = await own.api.get<{ id: string }[]>(`/admin/makerspace/${own.api.makerspaceId}/backups`);
    const twice = await own.api.call("POST", `/admin/makerspace/${own.api.makerspaceId}/restores`, { archive: backup.id }, false);
    expect(twice.status, "a second restore while one is open").toBe(409);
    await typed.fill(own.slug);
    await go.click();
    await confirmIdentity(page, PLATFORM, async () => {
      if (await go.isVisible() && await go.isEnabled()) await go.click();
      await expect(ownText(flow, "Restored.", { exact: true })).toBeVisible({ timeout: 420_000 });
    });
    expect(await auditRows(own.api, "backup.space_restore_completed")).toHaveLength(1);
    expect((await own.api.get<{ stage: string }>(`/admin/space-restores/${running.id}`)).stage).toBe("completed");
  });

  await test.step("the changes are gone, the rest is there, sign-in works, the neighbour kept its item", async () => {
    expect((await own.api.get<{ name: string; total_quantity: number }>(`/admin/inventory/${kept.id}`))).toMatchObject({ name: kept.name, total_quantity: 3 });
    expect((await own.api.call("GET", `/admin/inventory/${extra.id}`, undefined, false)).status).toBe(404);
    expect((await next.api.get<{ name: string }>(`/admin/inventory/${neighbour.id}`)).name).toBe(neighbour.name);
    const manager = await page.context().browser()!.newContext({ viewport: DESK });
    const desk = await manager.newPage();
    await staffConsole(desk, "inventory", own.manager.account, own.slug);
    await expect(desk.getByText(kept.name).first()).toBeVisible({ timeout: 20_000 });
    await expect(ownText(desk, extra.name)).toHaveCount(0);
    await manager.close();
  });
});

test("the whole platform is archived and downloaded encrypted; a restore needs the right word", async ({ page }) => {
  test.setTimeout(900_000);
  await platformConsole(page, "/admin/platform-data");
  const make = page.getByRole("button", { name: "Create full deployment archive" });
  await expect(make, "the test stack runs in host mode with its own backup key").toBeVisible({ timeout: 20_000 });
  const download = page.getByRole("button", { name: "Download", exact: true });
  // Earlier archives are still listed: count them only once the list is there.
  await page.reload();
  await expect(make).toBeVisible({ timeout: 20_000 });
  await page.waitForLoadState("networkidle");
  const had = await download.count();
  await make.click();
  await confirmIdentity(page, PLATFORM, async () => {
    if (await make.isEnabled() && await ownText(page, /^(Pending|Running|Finishing)$/).count() === 0 && await download.count() === had) await make.click();
    await expect.poll(() => download.count(), { timeout: 600_000, intervals: [2_000] }).toBeGreaterThan(had);
  });
  const file = page.waitForEvent("download");
  await download.first().click();
  const saved = await readFile(await (await file).path());
  expect(saved.subarray(0, 21).toString("utf8"), "the archive leaves the server encrypted").toBe("age-encryption.org/v1");

  await page.getByRole("button", { name: /^Restore from a backup…?$/ }).click();
  const dialog = page.getByRole("dialog", { name: "Restore this deployment" });
  await expect(ownText(dialog, /All users may lose access while the restore runs\./)).toBeVisible();
  const start = dialog.getByRole("button", { name: "Start restore…" });
  await expect(start).toBeDisabled();
  await dialog.getByLabel("Type deployment to confirm").fill("restore");
  await expect(start).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog).toBeHidden();
});
