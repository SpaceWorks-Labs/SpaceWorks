import { expect, test } from "@playwright/test";

import { ownText, SEED } from "../helpers";
import { MANAGER, StaffApi, memberApi, memberArea, rowsOf, staffConsole, unique } from "../r2";
import { seedOrganization } from "../ui-overlap/seedResources";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, makeReadyToBorrow, newMember, newPerson, newProduct,
  newStaff, platformApi, withFeaturesOff, withJoining, withModuleOff,
} from "./support-a";
import { confirmIdentity, guestPassCode, memberPage, newVisitorAccount, openSection, rosterAction, space } from "./support-b";

// J23, the parts of membership no other spec touches. Joining and renewing is r3-membership-join-renew.spec.ts; member
// cards and their check page are r2-id-card.spec.ts.

test.setTimeout(300_000);
const inDays = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);

test("day pass: put on sale, bought by a visitor, checked at the desk, sold out, withdrawn", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.guest_passes", "membership.day_passes"]);
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  await staff.patch(`${base}/guest-pass-policy`, { day_pass_daily_cap: null, hard_visit_cap: null });
  const name = unique("Day bench");
  const guest = await newVisitorAccount(request, "Dana");
  const late = await newVisitorAccount(request, "Lars");
  const visitor = await newPerson(browser, PHONE);
  await page.setViewportSize(DESK);

  await test.step("staff put one pass a day on sale", async () => {
    await staffConsole(page, "settings/guest-passes");
    await page.getByRole("button", { name: "Add a day pass" }).click();
    const form = page.getByRole("dialog", { name: "Add a day pass" });
    await form.getByLabel("Name", { exact: true }).fill(name);
    await form.getByLabel("Price", { exact: true }).fill("0");
    await form.getByLabel("Passes per day").fill("1");
    await form.getByLabel("On sale").check();
    await form.getByLabel("Show on the public page and in the member area").check();
    await form.getByRole("button", { name: "Save day pass" }).click();
    await expect(page.getByRole("listitem").filter({ hasText: name })).toContainText("On sale", { timeout: 15_000 });
  });

  await test.step("a visitor finds it on the public page and gets it", async () => {
    await visitor.goto(space(""));
    await expect(ownText(visitor, "Visit for a day").or(ownText(visitor, "Not a member? A day pass lets you use the space for one day.")).first()).toBeVisible({ timeout: 15_000 });
    await expect(visitor.getByRole("link", { name: "Get a day pass" })).toBeVisible();
    await memberArea(visitor, "", guest.account);
    await visitor.getByRole("button", { name: `Buy ${name}` }).click();
    await expect(ownText(visitor, "Your day pass is ready. It appears under My passes.")).toBeVisible({ timeout: 15_000 });
    await expect(visitor.getByRole("heading", { name: "My passes" })).toBeVisible();
    await expectNoSideScroll(visitor);
  });

  await test.step("the second visitor of the day is told it is sold out", async () => {
    const second = await newPerson(browser, PHONE);
    await memberArea(second, "", late.account);
    await second.getByRole("button", { name: `Buy ${name}` }).click();
    await expect(ownText(second, "This day pass is sold out for that day.")).toBeVisible({ timeout: 15_000 });
    await second.close();
  });

  const { passes } = await guest.api.get<{ passes: { id: number; status: string }[] }>(`/member/makerspaces/${staff.makerspaceId}/guest-passes`);
  expect(passes).toHaveLength(1);
  const code = guestPassCode(passes[0].id);
  await test.step("the desk: a good pass, a made-up code, then the withdrawn pass", async () => {
    await staffConsole(page, "members?section=guests");
    const check = page.getByRole("region", { name: "Check a guest pass" });
    const scan = async (value: string) => {
      await check.getByLabel("Pass code").fill(value);
      await check.getByRole("button", { name: "Check pass" }).click();
    };
    await scan(code);
    await expect(check.getByRole("status")).toContainText("Valid pass", { timeout: 15_000 });
    await expect(check.getByRole("status")).toContainText("Dana");
    await scan(`gp1.${passes[0].id}.${"0".repeat(32)}`);
    await expect(check.getByRole("status")).toContainText("This code isn't a pass from this space.");

    const row = page.getByRole("listitem").filter({ hasText: "Dana" }).filter({ hasText: "Day pass" }).first();
    await row.getByRole("button", { name: "Withdraw pass" }).click();
    const sure = page.getByRole("dialog", { name: /^Withdraw .* pass$/ });
    await sure.getByLabel("Decision reason").fill("Left early");
    await sure.getByRole("button", { name: "Confirm decision" }).click();
    await expect(sure).toBeHidden({ timeout: 15_000 });
    await scan(code);
    await expect(check.getByRole("status")).toContainText("This pass was withdrawn.");
  });
  await test.step("day passes off: nothing is for sale", async () => {
    await withFeaturesOff(staff, ["membership.day_passes"], async () => {
      await expectOff(staff, `${base}/day-pass-products`, "capability_disabled");
      await visitor.goto(space(""));
      await expect(visitor.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
      await visitor.waitForLoadState("networkidle");
      await expect(visitor.getByRole("link", { name: "Get a day pass" })).toHaveCount(0);
    });
  });
  await visitor.close();
});

test("a paused member cannot borrow and sees why; resuming lets them borrow again", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.freeze"]);
  const person = await newMember(staff, "Petra");
  const api = await makeReadyToBorrow(staff, person);
  const item = await newProduct(staff, "Pause drill", 2);
  const ask = () => api.call<{ code?: string }>("POST", "/public/makerspace/requests", { requested_for: unique("Pause loan"), items: [{ product_id: item.id, quantity: 1 }] }, false);
  await page.setViewportSize(DESK);
  await rosterAction(page, person, "Terms");
  const pause = page.getByRole("region", { name: "Membership pause" });
  await pause.getByLabel("Resumes on").fill(inDays(20));
  await pause.getByLabel(/^Reason/).fill("Travelling");
  await pause.getByRole("button", { name: "Pause membership" }).click();
  await expect(pause.getByText(/^Paused until .*Travelling/)).toBeVisible({ timeout: 15_000 });

  const phone = await memberPage(browser, person, "", PHONE);
  await expect(phone.getByText(/^Your membership is paused until .*borrowing is suspended/).first()).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(phone);
  const refused = await ask();
  expect(refused.status, "a paused member may not ask to borrow").toBeGreaterThanOrEqual(400);
  expect(refused.status).toBeLessThan(500);
  await expect(phone.getByRole("link", { name: /pay/i }).filter({ hasText: /due/i }), "nothing is charged while paused").toHaveCount(0);

  await staffConsole(page, "members?section=pauses");
  await page.getByRole("button", { name: /^Resume now: Petra/ }).click();
  await expect(page.getByRole("button", { name: /^Resume now: Petra/ })).toHaveCount(0, { timeout: 15_000 });
  expect((await ask()).status).toBe(201);
  await phone.close();
});

test("a member vouches for an applicant; a former member cannot", async ({ request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.vouching"]);
  const voucher = await newMember(staff, "Vera");
  const former = await newMember(staff, "Fred");
  const applicant = await newVisitorAccount(request, "Ada");
  const settings = { join_mode: "vouch", payment_timing: "after_activation", joining_fee: "0", application_schema: null, default_plan: null, join_order: "form_first" };
  await staff.patch(`/admin/makerspaces/${staff.makerspaceId}/membership-admission`, {
    vouches_required: 1, voucher_min_tenure_days: 0, voucher_pending_limit: 5, vouch_replaces_approval: true,
  });
  await withJoining(staff, settings, async () => {
    const page = await newPerson(browser, PHONE);
    await memberArea(page, "", applicant.account);
    await page.getByRole("button", { name: /^(Request to join|Join instantly)$/ }).click();
    const line = ownText(page, /^Share the code [A-Z0-9]{8} with an eligible member/);
    await expect(line).toBeVisible({ timeout: 15_000 });
    const code = (await line.innerText()).match(/code ([A-Z0-9]{8})/)![1];
    const own = await (await memberApi(request, applicant.account)).get<{ id: number }>(`/member/makerspaces/${staff.makerspaceId}/admission`);

    const gone = await memberApi(request, former.account);
    await staff.post(`/admin/memberships/${former.membershipId}/revoke`, { reason: "Membership ended" });
    const refused = await gone.call("POST", `/member/makerspaces/${staff.makerspaceId}/admission/${code}/vouch`, { confirm: true }, false);
    expect(refused.status, "someone whose own membership ended cannot vouch").toBe(403);

    const friend = await memberPage(browser, voucher, "", PHONE);
    const vouch = friend.getByRole("main");
    await vouch.getByLabel("Vouch code").fill(code);
    await vouch.getByRole("button", { name: "Find applicant" }).click();
    await vouch.getByRole("button", { name: "Record my vouch" }).click();
    await expect(ownText(vouch, "Your vouch is recorded.")).toBeVisible({ timeout: 15_000 });
    await vouch.getByRole("button", { name: "Record my vouch" }).click();
    await expect(vouch.getByText("You have already vouched for this application.").or(vouch.getByText("This application cannot receive a vouch."))).toBeVisible({ timeout: 15_000 });
    await expect.poll(async () => (await staff.membershipOf(applicant.account)).status, { timeout: 15_000 }).toBe("active");
    await expectAudit(staff, "membership.vouched", own.id, voucher.userId);
    await friend.close();
    await page.close();
  });
});

test("a unit and a grouping are set on a member; a unit-limited staff member sees only their own unit", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.units", "membership.unit_scoped_staff", "membership.groupings"]);
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  const unit = await staff.post<{ id: number; name: string }>(`${base}/member-units`, { name: unique("North branch") });
  const skill = await staff.post<{ id: number; name: string }>(`${base}/grouping-dimensions`, { name: unique("Skill"), kind: "list" });
  await staff.post(`${base}/grouping-dimensions/${skill.id}/values`, { name: "Turner" });
  const inside = await newMember(staff, "Nils");
  const outside = await newMember(staff, "Otto");
  const lead = await newStaff(request, staff, "Lena", "space_manager");

  await page.setViewportSize(DESK);
  await rosterAction(page, inside, "Terms");
  const unitField = page.getByRole("region", { name: "Unit", exact: true });
  await unitField.getByLabel("Unit").selectOption(String(unit.id));
  await unitField.getByRole("button", { name: "Save unit" }).click();
  await expect(unitField.getByText(`Now in ${unit.name}.`)).toBeVisible({ timeout: 15_000 });
  const groups = page.getByRole("region", { name: "Groupings", exact: true });
  await groups.getByLabel(skill.name).selectOption({ label: "Turner" });
  await groups.getByRole("button", { name: "Save groupings" }).click();
  await expect(ownText(groups, "Groupings saved.")).toBeVisible({ timeout: 15_000 });

  await staff.put(`${base}/staff/${lead.membershipId}/unit-scope`, { unit_id: unit.id });
  const limited = await StaffApi.openFor(request, lead.account, SEED.slug);
  const names = async (person: { account: { username: string } }) =>
    rowsOf(await limited.get<{ results: { id: number }[] }>(`/admin/memberships?makerspace_id=${staff.makerspaceId}&q=${person.account.username}`)).length;
  expect(await names(inside)).toBe(1);
  expect(await names(outside), "a member of another unit stays hidden").toBe(0);
  const desk = await newPerson(browser, DESK);
  await staffConsole(desk, `members?q=${outside.account.username}`, lead.account);
  await expect(ownText(desk, /^No members (yet|on this page)\./).first()).toBeVisible({ timeout: 15_000 });
  await expect(ownText(desk, "Otto Journey")).toHaveCount(0);
  await desk.goto(space(`admin/members?q=${inside.account.username}`));
  await expect(desk.getByText("Nils Journey").first()).toBeVisible({ timeout: 15_000 });
  await desk.close();
});

test("a minor: recorded, signed for at the desk, cleared, and never shown in the directory", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.minors"]);
  const minor = await newMember(staff, unique("Mia"));
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  await staff.post(`${base}/guardian-terms`, { version: unique("terms").slice(0, 30), body: "I agree that my child uses the workshop with staff present." });
  await page.setViewportSize(DESK);
  await staffConsole(page, "members?section=minors");
  const desk = page.getByRole("region", { name: "Minors" });
  await desk.getByRole("button", { name: "Record a minor" }).click();
  const form = page.getByRole("dialog", { name: "Record a minor" });
  await form.getByLabel("Their e-mail or account number").fill(minor.account.email);
  await form.getByLabel("Date of birth").fill(inDays(-365 * 12));
  await form.getByLabel("Guardian's name").fill("Greta Guardian");
  await form.getByRole("button", { name: "Save", exact: true }).click();
  await expect(form).toBeHidden({ timeout: 15_000 });
  const row = desk.getByRole("listitem").filter({ hasText: minor.name });
  await expect(row).toContainText("Consent needed", { timeout: 15_000 });
  await expect(row, "staff see an age, never the birth date").not.toContainText(inDays(-365 * 12));

  await row.getByRole("button", { name: "Record desk signature" }).click();
  const sign = page.getByRole("dialog", { name: `Desk signature for ${minor.name}` });
  await sign.getByLabel("Guardian's full name as signed").fill("Greta Guardian");
  await sign.getByLabel("The guardian read and accepted the current consent text").check();
  await sign.getByRole("button", { name: "Record signature" }).click();
  await expect(row).toContainText(/Consent (until|on file)/, { timeout: 15_000 });

  const other = await newMember(staff, "Nora");
  const reader = await memberApi(request, other.account);
  const directory = await reader.get<{ members: { membership_id: number }[] }>(`/member/makerspaces/${staff.makerspaceId}/directory`);
  expect(directory.members.map((entry) => entry.membership_id), "a minor is not in the member directory").not.toContain(minor.membershipId);

  await row.getByRole("button", { name: "No longer a minor" }).click();
  const clear = page.getByRole("dialog", { name: "No longer a minor" });
  await clear.getByRole("button", { name: "No longer a minor" }).click();
  await expect(clear).toBeHidden({ timeout: 15_000 });
  await expect(row.getByText("No longer a minor", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(row.getByRole("button", { name: "Record desk signature" })).toHaveCount(0, { timeout: 15_000 });
});

test("lost and found: one thing goes back to its owner, another is given away", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.lost_found"]);
  const owner = await newMember(staff, "Olga");
  const scarf = unique("Blue scarf"), glove = unique("Single glove");
  await page.setViewportSize(DESK);
  await staffConsole(page, "members?section=lostfound");
  const log = page.getByRole("form", { name: "Log a found item" });
  for (const thing of [scarf, glove]) {
    await log.getByLabel("What was found").fill(thing);
    await log.getByLabel(/^Where/).fill("Bench 2");
    await log.getByLabel(/^Identifying details/).fill("A red thread in one corner");
    await log.getByRole("button", { name: "Log item" }).click();
    await expect(page.getByRole("listitem").filter({ hasText: thing })).toBeVisible({ timeout: 15_000 });
  }

  const phone = await memberPage(browser, owner, "", PHONE);
  await phone.getByRole("button", { name: `This is mine: ${scarf}` }).click();
  await expect(ownText(phone, "A red thread in one corner"), "the member is not told the proof").toHaveCount(0);
  await phone.getByLabel("How can staff tell it is yours?").fill("It has a red thread in one corner");
  await phone.getByRole("button", { name: "Send request" }).click();
  await expect(phone.getByRole("listitem").filter({ hasText: scarf }).getByText("You asked for this")).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(phone);

  await page.reload();
  const items = page.getByRole("region", { name: "Lost and found items" });
  await items.getByRole("button", { name: new RegExp(`^Hand over to .*: ${scarf}$`) }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Hand over" }).click();
  await expect(page.getByRole("dialog")).toBeHidden({ timeout: 15_000 });
  await expect(items.getByRole("listitem").filter({ hasText: scarf })).toHaveCount(0, { timeout: 15_000 });
  await items.getByRole("button", { name: `Dispose of ${glove}` }).click();
  await page.getByRole("dialog").getByLabel("What happened to it").fill("Given to charity");
  await page.getByRole("dialog").getByRole("button", { name: "Dispose" }).click();
  await expect(page.getByRole("dialog")).toBeHidden({ timeout: 15_000 });
  await items.getByLabel("Show").selectOption({ label: "Disposed of" });
  await expect(items.getByRole("listitem").filter({ hasText: glove })).toContainText("Given to charity", { timeout: 15_000 });
  const rows = rowsOf(await staff.get<{ results: { id: number; description: string; status: string; claimed_by: number | null }[] }>(`/admin/makerspaces/${staff.makerspaceId}/lost-found`));
  expect(rows.find((row) => row.description === scarf)).toMatchObject({ status: "claimed", claimed_by: owner.userId });
  expect(rows.find((row) => row.description === glove)).toMatchObject({ status: "disposed", claimed_by: null });
  const again = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/lost-found/${rows.find((row) => row.description === scarf)!.id}/dispose`, { note: "" }, false);
  expect(again.status, "a thing that went home cannot be thrown away").toBeGreaterThanOrEqual(400);
  await phone.close();
});

test("ID programme: a sheet with a bad row, a sign-up approved, and the sheet printed", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  const { organizationSlug } = await seedOrganization(request, staff);
  const platform = await platformApi(request);
  const [organization] = rowsOf(await platform.get<{ results: { id: number; slug: string }[] }>(`/admin/organizations/?search=${organizationSlug}`));
  const [programme] = await staff.get<{ id: number; name: string; slug: string; organization_slug: string }[]>(`/admin/organizations/${organization.id}/id-programmes`);
  await staff.patch(`/admin/id-programmes/${programme.id}`, { status: "active", registration_open: true, requires_approval: true, photo_mode: "none" });
  const applicant = await newVisitorAccount(request, "Ida");
  await page.setViewportSize(DESK);
  await staffConsole(page, "member-cards?cardsTab=programmes");
  const openProgramme = async () => {
    // The tab opens on the first organisation of the list, which need not be this one.
    await page.getByRole("combobox", { name: "Organisation", exact: true }).selectOption(String(organization.id));
    await page.getByRole("listitem").filter({ hasText: programme.name }).getByRole("button", { name: "Open", exact: true }).click();
  };
  await openProgramme();
  await openSection(page, "Import");
  const run = unique("row").toLowerCase().replace(/[^a-z0-9]/g, "");
  await page.getByLabel("CSV file (UTF-8, up to 2 MB)").setInputFiles({ name: "people.csv", mimeType: "text/csv",
    buffer: Buffer.from(`Name,Email\nIris ${run},${run}1@e2e.local\nIvan ${run},not-an-address\nInes ${run},${run}3@e2e.local\n`) });
  await expect(ownText(page, "3 rows. 2 will be added and 1 skipped.")).toBeVisible({ timeout: 15_000 });
  await expect(ownText(page, /^Row \d+: email not valid$/)).toBeVisible();
  await page.getByRole("button", { name: "Add 2 people" }).click();
  await expect(page.getByRole("row").filter({ hasText: `Iris ${run}` })).toContainText("Invite not accepted yet", { timeout: 15_000 });
  await expect(page.getByRole("row").filter({ hasText: `Ivan ${run}` })).toHaveCount(0);

  const phone = await newPerson(browser, PHONE);
  await memberArea(phone, "", applicant.account);
  await phone.goto(`/o/${programme.organization_slug}/ids/${programme.slug}`);
  await phone.getByRole("button", { name: "Ask to join" }).click();
  await expect(phone.getByText("Waiting for approval").first()).toBeVisible({ timeout: 15_000 });
  await page.reload();
  await openProgramme();
  // The programme keeps everyone from earlier runs, so this applicant is looked up by their own address.
  await page.getByLabel("Search by ID number or exact email").fill(applicant.account.email);
  await page.getByRole("button", { name: /^Actions for Ida/ }).click();
  await page.getByRole("menuitem", { name: "Approve" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Ida" })).toContainText("Approved", { timeout: 15_000 });
  await phone.reload();
  await expect(ownText(phone, "Your card is in My cards.")).toBeVisible({ timeout: 15_000 });

  await page.getByRole("button", { name: /^Print sheet of all approved cards/ }).click();
  const sheet = page.getByRole("dialog", { name: /^Print sheet/ });
  await expect(sheet.getByRole("img", { name: "Fronts, first sheet" }).or(ownText(sheet, "Fronts, first sheet")).first()).toBeVisible({ timeout: 30_000 });
  await sheet.getByRole("button", { name: "Start print job" }).click();
  const jobs = page.getByRole("list", { name: "Card jobs" }).getByRole("listitem");
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 90_000 }), jobs.first().getByRole("button", { name: "Download" }).click({ timeout: 80_000 })]);
  expect(download.suggestedFilename()).toMatch(/\.(pdf|zip)$/);
  await phone.close();
});

test("import five members, one of them twice: the preview says so and nobody is invited twice", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.setFeatures(["membership.import"]);
  const run = unique("imp").toLowerCase().replace(/[^a-z0-9]/g, "");
  const email = (index: number) => `${run}${index}@e2e.local`;
  await page.setViewportSize(DESK);
  await staffConsole(page, "members?section=import");
  await page.getByRole("button", { name: "Import members" }).click();
  await page.getByLabel(/^Member file/).setInputFiles({ name: "members.csv", mimeType: "text/csv",
    buffer: Buffer.from(["Email,Name", ...[1, 2, 3, 4].map((index) => `${email(index)},Import ${index}`), `${email(1).toUpperCase()},Import again`].join("\n")) });
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await expect(ownText(page, /4 new, 0 updated, 1 skipped/)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("row").filter({ hasText: "Email repeated in the file" })).toHaveCount(1);
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await confirmIdentity(page, MANAGER, () => expect(ownText(page, /^Invited 4, record only 0, updated 0, skipped 1\./)).toBeVisible({ timeout: 30_000 }));
  const found = rowsOf(await staff.get<{ results: { state: string }[] }>(
    `/admin/membership-requests?makerspace_id=${staff.makerspaceId}&q=${encodeURIComponent(email(1))}`));
  expect(found, "the repeated address has one open invitation").toHaveLength(1);
});

test("switched off, each of these parts goes from the member's screen, the console and the server", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  const parts = [
    { key: "membership.guest_passes", section: "guests", path: "guest-passes", tab: "Guests" },
    { key: "membership.freeze", section: "pauses", path: "membership-pauses", tab: "Pauses" },
    { key: "membership.minors", section: "minors", path: "minors", tab: "Minors" },
    { key: "membership.lost_found", section: "lostfound", path: "lost-found", tab: "Lost and found" },
    { key: "membership.units", section: "units", path: "member-units", tab: "Units" },
    { key: "membership.groupings", section: "groups", path: "grouping-dimensions", tab: "Groups" },
  ];
  await staff.setFeatures(parts.map((part) => part.key));
  await page.setViewportSize(DESK);
  await staffConsole(page, "members");
  const tabOf = (tab: string) => page.getByRole("main").getByRole("tab", { name: tab, exact: true });
  for (const { tab } of parts) await expect(tabOf(tab)).toBeVisible({ timeout: 15_000 });
  await withFeaturesOff(staff, parts.map((part) => part.key), async () => {
    for (const { section, path, tab } of parts) {
      await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/${path}`, "capability_disabled");
      await page.goto(space(`admin/members?section=${section}`));
      await expect(tabOf("Waivers")).toBeVisible({ timeout: 15_000 });
      await expect(tabOf(tab)).toHaveCount(0);
    }
  });
  await withModuleOff(staff, "membership", async () => {
    await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/membership-pauses`);
    const visitor = await newPerson(browser, PHONE);
    await visitor.goto(space(""));
    await expect(visitor.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
    await visitor.waitForLoadState("networkidle");
    await expect(visitor.getByRole("link", { name: "Get a day pass" })).toHaveCount(0);
    await visitor.close();
  });
  expect((await staff.get<{ units: unknown[] }>(`/admin/makerspaces/${staff.makerspaceId}/member-units`)).units, "nothing was deleted").toBeDefined();
});
