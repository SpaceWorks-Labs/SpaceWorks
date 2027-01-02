import { expect, test } from "@playwright/test";

import { watchConsoleMail } from "../consoleMail";
import { EVIDENCE_FIXTURE, ownText } from "../helpers";
import { StaffApi, publishedEvent, staffConsole, uiSignIn, unique } from "../r2";
import { DESK, newPerson, newProduct, platformApi } from "./support-a";
import { codeIn, confirmIdentity, newVisitorAccount, ownSpace, platformConsole, PLATFORM, pressSwitch, requireLocalStack } from "./support-b";

// J32, a new owner's first hour, from the mailed invitation on. The installer itself runs outside a browser; what it
// leaves behind is what `platformApi` makes here: an empty space. module-switch.spec.ts switches every module off and on.

test.setTimeout(300_000);
test.use({ viewport: DESK });
type Setup = { profile_set: boolean; contact_email_set: boolean; logo_set: boolean; hours_set: boolean; staff_invited: boolean; modules_chosen: boolean };

test("a new owner accepts the mailed invitation and the guided setup takes them through the first hour", async ({ page, request }) => {
  requireLocalStack();
  const platform = await platformApi(request);
  const first = unique("Fresh");
  const made = await platform.post<{ id: number; slug: string }>("/admin/makerspaces", {
    name: first, slug: first.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 45), organization_name: first,
  });
  const space = new StaffApi(request, platform.token, made.id);
  const owner = await newVisitorAccount(request, "Olive");
  const renamed = unique("Olive's");

  await test.step("the invitation is accepted with a code from the invited mailbox", async () => {
    const invitation = watchConsoleMail(owner.account.email, `Staff invitation to ${first}`);
    await space.post(`/admin/makerspaces/${made.id}/staff-roles/`, { email: owner.account.email, roles: ["space_manager"], machine_type_ids: [], machine_ids: [] });
    const link = await invitation.link("/staff-invitations/accept");
    await uiSignIn(page, owner.account, link, page.getByRole("button", { name: "Email me a code" }));
    const asked = new Date();
    await page.getByRole("button", { name: "Email me a code" }).click();
    await page.getByLabel("6-digit code").fill(await codeIn(owner.account.email, `Your code to accept a staff role at ${first}`, asked));
    await page.getByRole("button", { name: "Accept invitation" }).click();
    await expect(page.getByRole("heading", { name: "You're on the team" })).toBeVisible({ timeout: 15_000 });
    await page.getByRole("link", { name: "Open the staff console" }).click();
  });

  const card = page.getByRole("region", { name: /^Next steps for / });
  const wizard = page.getByRole("dialog", { name: /^Set up / });
  await test.step("the guided setup opens by itself, because nothing is set up yet", async () => {
    await expect.soft(wizard, "the owner's own invitation is not a step the owner has done").toBeVisible({ timeout: 20_000 });
    if (!(await wizard.isVisible())) await card.getByRole("button", { name: "Start guided setup" }).click();
    await expect(ownText(wizard, "Step 1 of 6")).toBeVisible();
  });

  await test.step("name, place and logo; closing half way keeps the place", async () => {
    await wizard.getByLabel("Space name").fill(renamed);
    await wizard.getByRole("button", { name: "Save and continue" }).click();
    await expect(wizard.getByRole("heading", { name: "Location, time zone, currency and contact email" })).toBeVisible({ timeout: 15_000 });
    await expect(wizard.getByLabel("Currency", { exact: true })).toHaveValue(/^[A-Z]{3}$/, { timeout: 15_000 });
    await wizard.getByLabel("Address", { exact: true }).fill("1 Journey Lane");
    await wizard.getByLabel("Contact email (recommended)").fill(owner.account.email);
    await wizard.getByRole("button", { name: "Save and continue" }).click();
    await expect(wizard.getByRole("heading", { name: "Add your logo" })).toBeVisible({ timeout: 15_000 });
    await wizard.getByLabel("Logo", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
    await expect(wizard.getByRole("img", { name: "Logo" })).toBeVisible({ timeout: 30_000 });
    await expect.poll(async () => (await setup(space)).logo_set, { timeout: 30_000 }).toBe(true);
    await wizard.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(wizard.getByRole("heading", { name: "Set your opening hours" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(wizard).toBeHidden();
    await page.reload();
    await expect(page.getByRole("heading", { name: new RegExp(`^Next steps for ${renamed}`) })).toBeVisible({ timeout: 20_000 });
    await expect(wizard, "it does not force itself on somebody who left").toBeHidden();
  });
  const done = async () => Number((await card.getByRole("heading").first().innerText()).match(/(\d+) of \d+ done/)?.[1]);
  await expect.poll(done, { message: "the card has counted the steps" }).toBeGreaterThanOrEqual(0);
  const before = await done();

  await test.step("the rest: hours, areas, a colleague", async () => {
    await card.getByRole("button", { name: "Continue guided setup" }).click();
    await expect(wizard.getByRole("heading", { name: "Set your opening hours" })).toBeVisible();
    await wizard.getByRole("button", { name: "Save and continue" }).click();
    await expect(wizard.getByRole("heading", { name: "Choose what your space runs" })).toBeVisible({ timeout: 15_000 });
    await expect(wizard.getByRole("checkbox", { name: /^Inventory and lending/ })).toBeVisible({ timeout: 15_000 });
    await wizard.getByRole("button", { name: "Save and continue" }).click();
    await expect(wizard.getByRole("heading", { name: "Invite your staff" })).toBeVisible({ timeout: 15_000 });
    const colleague = `${unique("helper").toLowerCase().replace(/[^a-z0-9]/g, "")}@e2e.local`;
    await wizard.getByLabel("Their email").fill(colleague);
    await expect(ownText(wizard, /This invitation isn't sent yet\./)).toBeVisible();
    await wizard.getByRole("checkbox", { name: "Inventory Manager" }).check();
    const mail = watchConsoleMail(colleague, `Staff invitation to ${renamed}`);
    await wizard.getByRole("button", { name: "Send invitation" }).click();
    await expect(ownText(wizard, `Invited so far: ${colleague}`)).toBeVisible({ timeout: 15_000 });
    expect(await mail.link("/staff-invitations/accept")).toContain("token=");
    await wizard.getByRole("button", { name: "Finish" }).click();
    await expect(wizard).toBeHidden();
    await expect.poll(done, { message: "the card counts what was really done" }).toBeGreaterThan(before);
    expect(await setup(space)).toMatchObject({ profile_set: true, contact_email_set: true, logo_set: true, hours_set: true, staff_invited: true, modules_chosen: true });
    expect((await space.get<{ name: string }>(`/admin/makerspaces/${made.id}`)).name).toBe(renamed);
  });
});

const setup = (space: StaffApi) => space.get<Setup>(`/admin/makerspace/${space.makerspaceId}/setup-state`);

test("areas are switched on and off with what depends on them named first; the platform purges one area's data", async ({ page, request, browser }) => {
  const own = await ownSpace(request, "Areas");
  const other = await ownSpace(request, "Neighbour");
  await own.api.installModules("machine_service", "public_inventory");
  await other.api.installModules("events");
  await staffConsole(page, "modules", own.manager.account, own.slug);
  const events = { key: "events", label: "Events" };
  const entry = page.getByRole("navigation").getByRole("link", { name: "Events", exact: true });

  await test.step("events on: its page is in the menu at once; the notice takes it back", async () => {
    await expect(entry).toHaveCount(0);
    await pressSwitch(page, events, true, own.slug);
    await expect(entry.first()).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: "Undo", exact: true }).click();
    await expect(page.getByRole("switch", { name: "Events", exact: true })).not.toBeChecked({ timeout: 15_000 });
    await expect(entry).toHaveCount(0);
    expect((await setup(own.api)).modules_chosen).toBe(true);
  });

  await test.step("a needed area names what goes with it, and Cancel changes nothing", async () => {
    for (const [key, label, needs] of [["machines", "Machines", "Machine service"], ["member_accounts", "Member accounts", "Membership"]]) {
      await page.getByLabel("Search areas and features").fill(key);
      const control = page.getByRole("switch", { name: label, exact: true }).first();
      await control.click();
      const dialog = page.getByRole("dialog", { name: `Switch off ${label}?` });
      await expect(ownText(dialog, `${needs} (needs ${label})`)).toBeVisible();
      await expect(ownText(dialog, /Nothing is deleted\./)).toBeVisible();
      await dialog.getByRole("button", { name: "Cancel" }).click();
      await expect(dialog).toBeHidden();
      await expect(control).toBeChecked();
    }
    const refused = await own.api.call("POST", `/admin/makerspace/${own.api.makerspaceId}/modules/uninstall`, { key: "machines" }, false);
    expect(refused.status, "the server keeps the order as well").toBeGreaterThanOrEqual(400);
  });

  await test.step("a core area has no switch; the Space Manager has no purge", async () => {
    await page.getByLabel("Search areas and features").fill("staff_admin");
    await expect(page.getByText(/Always on\. This is part of the core system/).first()).toBeVisible();
    await expect(page.getByRole("switch", { name: "Staff admin", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Open this space's module purge" })).toHaveCount(0);
    const api = await StaffApi.openFor(request, own.manager.account, own.slug);
    const purge = await api.call("POST", `/admin/platform/spaces/${own.api.makerspaceId}/module-purge`, { key: "events", confirm: "events" }, false);
    expect([403, 404]).toContain(purge.status);
  });

  await test.step("the platform purges the events of this space only", async () => {
    await own.api.installModules("events");
    await publishedEvent(own.api, unique("Purged evening"));
    const kept = await publishedEvent(other.api, unique("Kept evening"));
    const item = await newProduct(own.api, "Kept drill", 2);
    await pressSwitch(page, events, false, own.slug);
    const list = (space: typeof own) => space.api.get<{ results: { id: number }[] }>(`/admin/makerspaces/${space.api.makerspaceId}/events/`);

    const operator = await newPerson(browser, DESK);
    await platformConsole(operator, `/m/${own.slug}/admin/modules`);
    await operator.getByRole("button", { name: "Open this space's module purge" }).click();
    const drawer = operator.getByRole("dialog", { name: `Module data of ${own.name}` });
    await drawer.getByRole("button", { name: "Preview purge of Events" }).click();
    const preview = drawer.getByRole("region", { name: "Purge preview" });
    await expect(preview.getByRole("term").filter({ hasText: /event/i }).first()).toBeVisible({ timeout: 15_000 });
    await preview.getByRole("button", { name: "Purge module data…" }).click();
    const confirm = operator.getByRole("dialog", { name: "Purge Events data" });
    const purge = confirm.getByRole("button", { name: "Purge for good" });
    await confirm.getByLabel("Type events to confirm").fill("event");
    await expect(purge).toBeDisabled();
    await confirm.getByLabel("Type events to confirm").fill("events");
    await purge.click();
    await confirmIdentity(operator, PLATFORM, async () => {
      if (await confirm.isVisible() && await purge.isEnabled()) await purge.click();
      await expect(operator.getByText("Module data purged.").first()).toBeVisible({ timeout: 30_000 });
    });

    await own.api.installModules("events");
    expect((await list(own)).results).toEqual([]);
    expect((await list(other)).results.map((row) => row.id)).toContain(kept.id);
    expect((await own.api.get<{ name: string }>(`/admin/inventory/${item.id}`)).name).toBe(item.name);
  });
});
