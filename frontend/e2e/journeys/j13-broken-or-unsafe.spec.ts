import { expect, test, type Locator, type Page } from "@playwright/test";

import { ownText, EVIDENCE_FIXTURE, SEED, alerts } from "../helpers";
import { StaffApi, isoIn, localInput, memberApi, memberArea, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, allRows, expectAudit, expectNoSideScroll, expectOff, expectPlainWords, expectStaffPageGone, expectStock, fromMenu,
  makeReadyToBorrow, newMachine, newMachineManager, newMember, newPerson, newProduct, newStaff, openActionCard, space, withFeaturesOff,
} from "./support-a";

// J13: a member finds a broken machine and something unsafe; a technician repairs it on a phone, staff follow the
// incident to its end, and a tagged-out machine cannot be used or booked until it is signed off.
// r3-repairs.spec walks a repair through the API, and r3-incidents.spec covers a member's near miss in the browser
// with its follow-up through the API: here the staff side is on the screen.

type Issue = { id: number; title: string; state: string; parts: { kind: string }[]; events: { kind: string }[]; photos: unknown[]; payout_entry_id: number | null };
type Incident = { id: number; title: string; status: string; actions: { done?: boolean }[] };

const stepDialog = (page: Page, name: string): Locator => page.getByRole("dialog", { name });

test("a member reports a broken machine and a technician repairs it, from triage to closed", async ({ browser, request }) => {
  test.setTimeout(420_000);
  const staff = await StaffApi.open(request);
  const machine = await newMachine(staff, "Journey bandsaw");
  await staff.enableFeatures("machines.sessions", "machines.issue_reporting", "machines.maintenance", "machines.repairs");
  const part = await newProduct(staff, "Journey saw blade", 5);
  const person = await newMember(staff, "Finder");
  await makeReadyToBorrow(staff, person);
  const technician = await newStaff(request, staff, "Fixer", "technician");
  const other = await newStaff(request, staff, "Other fixer", "technician");
  const contact = await staff.post<{ id: number; name: string }>(`/admin/makerspaces/${staff.makerspaceId}/technicians`, { person_id: technician.userId });
  const title = unique("Blade slips");
  const read = (id: number) => staff.get<Issue>(`/admin/issues/${id}`);
  const member = await newPerson(browser, PHONE);
  const desk = await newPerson(browser, DESK);
  const phone = await newPerson(browser, PHONE);
  try {
    await memberArea(member, "", person.account);
    await member.goto(space(`machines/${machine.id}/use`));
    await member.getByRole("button", { name: "Report this machine broken" }).click();
    const report = stepDialog(member, "Report a problem");
    await expect(report.getByRole("button", { name: "Send report" }), "a report says what is wrong").toBeDisabled();
    await report.getByLabel("What's wrong").fill(title);
    await report.getByLabel("Photos (optional)").setInputFiles(EVIDENCE_FIXTURE);
    await report.getByRole("button", { name: "Send report" }).click();
    await expect(ownText(report, "Thanks. The space has your report and will email you when it is fixed.")).toBeVisible({ timeout: 20_000 });
    await expectNoSideScroll(member);
    const issue = (await allRows<Issue>(staff, `/admin/makerspaces/${staff.makerspaceId}/issues?state=reported`)).find((row) => row.title === title);
    expect(issue, "the report is in the queue").toBeTruthy();
    const id = issue!.id;
    expect((await read(id)).photos, "with its photo").toHaveLength(1);

    await staffConsole(desk, `repairs?issue=${id}`);
    await expect(desk.getByRole("heading", { name: title })).toBeVisible({ timeout: 15_000 });
    await desk.getByRole("button", { name: "Triage", exact: true }).click();
    const triage = stepDialog(desk, "Triage this report");
    await triage.getByLabel("Priority").selectOption("high");
    await triage.getByRole("button", { name: "Triage", exact: true }).click();
    await expect(triage).toBeHidden({ timeout: 15_000 });
    await fromMenu(desk, desk.getByRole("main"), "Send to technicians");
    const send = stepDialog(desk, "Send to technicians");
    await send.getByRole("checkbox", { name: new RegExp(contact.name) }).check();
    await send.getByRole("button", { name: "Send to 1 technician" }).click();
    await expect(send).toBeHidden({ timeout: 20_000 });
    expect((await read(id)).state).toBe("assigned");

    // Someone who was not given the job neither sees nor works it.
    const otherApi = await StaffApi.open(request, other.account);
    expect([403, 404]).toContain((await otherApi.call("GET", `/admin/issues/${id}`, undefined, false)).status);
    expect([403, 404]).toContain((await otherApi.call("POST", `/admin/issues/${id}/start`, {}, false)).status);

    await staffConsole(phone, "repairs", technician.account);
    await phone.getByRole("button", { name: new RegExp(`^${title}`) }).click();
    await phone.getByRole("button", { name: "Start work" }).click();
    await expect.poll(async () => (await read(id)).state).toBe("in_progress");
    await fromMenu(phone, phone.getByRole("main"), "Log a visit");
    const visit = stepDialog(phone, "Log a visit");
    await visit.getByLabel("What happened").fill("Tension spring is worn.");
    await visit.getByRole("button", { name: "Log visit" }).click();
    await expect(visit).toBeHidden({ timeout: 15_000 });
    await fromMenu(phone, phone.getByRole("main"), "Part used");
    const used = stepDialog(phone, "Part used");
    // Someone who can read the inventory picks from a list; a technician who cannot types the number they were given.
    const item = used.getByLabel(/^Inventory item/);
    if (await item.evaluate((node) => node.tagName) === "SELECT") await item.selectOption(String(part.id));
    else await item.fill(String(part.id));
    await used.getByLabel("How many").fill("2");
    await used.getByRole("button", { name: "Take from stock" }).click();
    await expect(used).toBeHidden({ timeout: 15_000 });
    await expectStock(staff, part.id, { available_quantity: 3 });
    await fromMenu(phone, phone.getByRole("main"), "Record a quote");
    const quote = stepDialog(phone, "Record a quote");
    await quote.getByLabel("Amount", { exact: true }).fill("120");
    await quote.getByRole("button", { name: "Save quote" }).click();
    await expect(quote).toBeHidden({ timeout: 15_000 });
    await expectNoSideScroll(phone);

    await desk.reload();
    await expect(ownText(desk, "Quote awaiting approval")).toBeVisible({ timeout: 15_000 });
    await fromMenu(desk, desk.getByRole("main"), "Approve quote");
    await stepDialog(desk, "Approve the quote").getByRole("button", { name: "Approve", exact: true }).click();
    await expect(desk.getByText("Quote approved").first()).toBeVisible({ timeout: 15_000 });
    await fromMenu(desk, desk.getByRole("main"), "Record payout");
    await stepDialog(desk, "Record the payout").getByRole("button", { name: "Record payout" }).click();
    await expect.poll(async () => (await read(id)).payout_entry_id, { message: "the payout is in the ledger" }).not.toBeNull();

    await phone.reload();
    await phone.getByRole("button", { name: "Mark fixed", exact: true }).click();
    const fix = stepDialog(phone, "Mark fixed");
    await expect(fix.getByRole("button", { name: "Mark fixed" }), "a fix says what was done").toBeDisabled();
    await fix.getByLabel("What was fixed").fill("New spring and blade.");
    await fix.getByRole("button", { name: "Mark fixed" }).click();
    await expect(fix).toBeHidden({ timeout: 15_000 });
    await desk.reload();
    await desk.getByRole("button", { name: "Close", exact: true }).click();
    await stepDialog(desk, "Close this issue").getByRole("button", { name: "Close", exact: true }).last().click();
    await expect.poll(async () => (await read(id)).state).toBe("closed");

    const done = await read(id);
    expect(done.parts.filter((row) => row.kind === "used")).toHaveLength(1);
    await expectStock(staff, part.id, { available_quantity: 3 });
    const second = await staff.call("POST", `/admin/issues/${id}/payout`, { amount: "120", currency: "inr", method: "cash" }, false);
    expect(second.status, "a repair is paid once").toBeGreaterThanOrEqual(400);
    expect(second.status).toBeLessThan(500);
    await expect(desk.getByRole("region", { name: "History" }).getByText("Work started")).toBeVisible();
  } finally {
    await member.context().close();
    await desk.context().close();
    await phone.context().close();
  }
});

test("staff follow a reported incident to its end, and another member cannot see it", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("membership");
  await staff.enableFeatures("safety.incidents");
  const reporter = await memberApi(request, (await newMember(staff, "Reporter")).account);
  const outsider = await newMember(staff, "Outsider");
  const title = unique("Guard left open");
  const path = `/member/makerspaces/${staff.makerspaceId}/incidents`;
  await reporter.post(path, { kind: "near_miss", severity: "low", title, description: "Nobody was hurt." });
  const incident = (await allRows<Incident>(staff, `/admin/makerspaces/${staff.makerspaceId}/incidents`)).find((row) => row.title === title)!;
  const read = () => staff.get<Incident>(`/admin/incidents/${incident.id}`);
  const desk = await newPerson(browser, PHONE);
  const member = await newPerson(browser, PHONE);
  try {
    await staffConsole(desk, `incidents?incident=${incident.id}`);
    await expect(desk.getByRole("heading", { name: title })).toBeVisible({ timeout: 15_000 });
    await desk.getByLabel("New follow-up action").fill("Fit an interlock");
    await desk.getByRole("button", { name: "Add action" }).click();
    await desk.getByRole("button", { name: "Mark done: Fit an interlock" }).click();
    await expect(desk.getByRole("button", { name: "Reopen: Fit an interlock" })).toBeVisible({ timeout: 15_000 });
    const triage = desk.getByRole("region", { name: "Triage" });
    await triage.getByLabel("Severity").selectOption({ label: "High" });
    await triage.getByLabel("Status").selectOption({ label: "Resolved" });
    await triage.getByLabel("Resolution note").fill("Interlock fitted.");
    await triage.getByRole("button", { name: "Save triage" }).click();
    await expect.poll(async () => (await read()).status).toBe("resolved");
    expect((await read()).actions).toHaveLength(1);
    await expectNoSideScroll(desk);

    const other = await memberApi(request, outsider.account);
    expect(rowsOf(await other.get<{ results: Incident[] }>(path)).map((row) => row.title)).not.toContain(title);
    expect([403, 404]).toContain((await other.call("GET", `/admin/incidents/${incident.id}`, undefined, false)).status);
    await memberArea(member, "", outsider.account);
    await expect(member.getByRole("heading", { name: "Your reports" })).toBeVisible({ timeout: 15_000 });
    await expect(ownText(member, title)).toHaveCount(0);
  } finally {
    await desk.context().close();
    await member.context().close();
  }
});

test("a tagged-out machine cannot be started or booked, and works again once it is signed off", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("bookings", "membership");
  const machine = await newMachine(staff, "Journey grinder");
  await staff.enableFeatures("machines.sessions", "machines.time_booking", "safety.tagout");
  const bookable = await staff.post<{ id: number; name: string; public_token: string }>(`/admin/makerspaces/${staff.makerspaceId}/spaces/`, {
    name: unique("Journey grinder time"), kind: "machine", is_public: true, capacity: 1, machine: machine.id,
  });
  const person = await newMember(staff, "User");
  const memberSide = await makeReadyToBorrow(staff, person);
  const mechanic = await newMachineManager(request, staff, "Safety", machine.typeId);
  const startsAt = isoIn(28, 0);
  const endsAt = isoIn(29, 0);
  const desk = await newPerson(browser, DESK);
  const member = await newPerson(browser, PHONE);
  const book = async () => {
    await member.goto(space(`bookings?space=${bookable.public_token}`));
    const panel = await openActionCard(member, "Choose a time");
    await panel.getByLabel("Starts").fill(localInput(startsAt));
    await panel.getByLabel("Ends").fill(localInput(endsAt));
    await panel.getByRole("button", { name: /^(Submit booking request|Book this slot)$/ }).click();
  };
  try {
    await staffConsole(desk, `machines?machine=${machine.id}`, mechanic.account);
    const drawer = desk.getByRole("dialog", { name: machine.name });
    await drawer.getByRole("tab", { name: "Safety" }).click();
    await expect(drawer.getByRole("button", { name: "Tag out machine" }), "a tag-out has a reason").toBeDisabled();
    await drawer.getByLabel("Reason", { exact: true }).fill("Wheel is cracked");
    await drawer.getByRole("button", { name: "Tag out machine" }).click();
    await expect(drawer.getByLabel("Sign-off note")).toBeVisible({ timeout: 15_000 });

    await memberArea(member, "", person.account);
    await member.goto(space(`machines/${machine.id}/use`));
    await expect(ownText(member, "This machine is tagged out for safety and cannot be used.")).toBeVisible({ timeout: 15_000 });
    await expect(member.getByRole("button", { name: "Start session" })).toBeDisabled();
    const refused = await memberSide.call<{ code: string; detail: string }>("POST", `/public/${SEED.slug}/spaces/${bookable.public_token}/book/`,
      { starts_at: startsAt, ends_at: endsAt, website: "" }, false);
    expect(refused.status).toBe(409);
    expect(refused.body.code).toBe("machine_tagged_out");
    await book();
    const why = alerts(member).first();
    await expectPlainWords(why);
    await expect(why, "the reason is the tag-out, not a taken slot").toContainText(/tagged out/i);

    const open = await staff.call<{ code: string }>("PATCH", `/admin/makerspaces/${staff.makerspaceId}`, {
      enabled_features: (await staff.features()).filter((key) => key !== "safety.tagout"),
    }, false);
    expect(open.status, "the lock-out cannot be lifted by switching the feature off").toBe(409);

    await drawer.getByLabel("Sign-off note").fill("Wheel replaced and tested");
    await drawer.getByRole("button", { name: "Sign off and release" }).click();
    await expect(drawer.getByRole("list", { name: "Tag-out history" }).getByText("Wheel is cracked")).toBeVisible({ timeout: 15_000 });
    await expectAudit(staff, "machine_downtime.ended", machine.id, mechanic.userId);
    await member.goto(space(`machines/${machine.id}/use`));
    await member.getByRole("button", { name: "Start session" }).click();
    await member.getByRole("button", { name: "Stop session" }).click();
    await expect(ownText(member, /^Session stopped after/)).toBeVisible({ timeout: 15_000 });
    await book();
    await expect.poll(async () => rowsOf(await staff.get<{ results: { id: number }[] }>(`/admin/spaces/${bookable.id}/bookings/`)).length).toBe(1);
  } finally {
    await desk.context().close();
    await member.context().close();
  }
});

test("repairs, incidents and tag-out each switch off", async ({ page, request }) => {
  test.setTimeout(180_000);
  const staff = await StaffApi.open(request);
  const machine = await newMachine(staff, "Journey sander");
  await staff.enableFeatures("machines.maintenance", "machines.issue_reporting", "machines.repairs", "inventory.repairs", "safety.incidents", "safety.tagout");
  await staffConsole(page, "inventory");
  await withFeaturesOff(staff, ["safety.incidents"], async () => {
    await expectOff(staff, `/admin/makerspaces/${staff.makerspaceId}/incidents`, "capability_disabled");
    await expectStaffPageGone(page, "incidents");
  });
  await withFeaturesOff(staff, ["safety.tagout"], async () => {
    await expectOff(staff, `/admin/machines/${machine.id}/tagout`, "capability_disabled");
    await page.goto(space(`admin/machines?machine=${machine.id}`));
    const drawer = page.getByRole("dialog", { name: machine.name });
    await expect(drawer.getByRole("tab", { name: "Overview" })).toBeVisible({ timeout: 15_000 });
    await expect(drawer.getByRole("tab", { name: "Safety" })).toHaveCount(0);
  });
  await withFeaturesOff(staff, ["machines.repairs", "inventory.repairs", "bookings.room_repairs"], async () => {
    await page.goto(space("admin/repairs"));
    // Maintenance keeps the page itself; only the repair jobs are gone.
    await expect(page.getByRole("heading", { name: "Repairs", exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("button", { name: "New repair job" })).toHaveCount(0);
    const refused = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/issues`,
      { subject_type: "machine", subject_id: machine.id, title: unique("Not possible"), description: "", priority: "normal" }, false);
    expect(refused.status).toBe(404);
  });
});
