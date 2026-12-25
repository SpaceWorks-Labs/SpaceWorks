import { expect, test } from "@playwright/test";

import { ownText, SEED } from "../helpers";
import { StaffApi, memberApi, memberArea, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectNoSideScroll, expectOff, makeReadyToBorrow, newMachine, newMachineManager, newMember, newPerson, space, withFeaturesOff,
  withModuleOff, type Machine,
} from "./support-a";

// J15: a member without access is refused, a space manager gives access, the member runs a timed session that is
// charged once, an instructor supervises another person, and revoked access stops the next session.
// The map speaks of certifications: they are retired (decision 319, capability_definitions.py) and machine access
// grants took their place, so those are what this journey gives and takes away.

type Session = { id: number; machine_id: number; minutes: number; status: string; charge_state: string; payment: { amount: string } | null };
type Charge = { id: number; subject_type: string; subject_id: number; amount: string };
type Supervised = { id: number; machine: number; is_open: boolean; instructor_name: string };

const NOT_GIVEN = "You have not been given access to this machine yet. Ask the machine's manager.";
const FEATURES = ["machines.sessions", "machines.supervised_sessions", "charges.enabled", "charges.machines"];

async function ready(staff: StaffApi) {
  await staff.installModules("machines", "membership", "presence");
  await staff.setFeatures(FEATURES, ["payments.machines", "charges.pricing", "charges.discounts", "billing.tax"]);
}

const sessionsOn = async (member: StaffApi, machine: Machine) =>
  rowsOf(await member.get<Session[] | { results: Session[] }>(`/member/machine-sessions?makerspace=${SEED.makerspaceId}`))
    .filter((row) => row.machine_id === machine.id);

for (const [size, viewport] of [["phone", PHONE], ["desktop", DESK]] as const) {
  test(`a member is given access, runs a charged session and loses access again, on a ${size}`, async ({ browser, request }) => {
    test.setTimeout(300_000);
    const staff = await StaffApi.open(request);
    await ready(staff);
    const machine = await newMachine(staff, "Journey mill", false);
    await staff.put(`/admin/makerspace/${staff.makerspaceId}/machine-type-pricing/${machine.typeId}`, {
      payment_enabled: true, rate_per_unit: "2.000", flat_fee: "0.000",
    });
    const person = await newMember(staff, unique("Miller"));
    const memberSide = await makeReadyToBorrow(staff, person);
    const member = await newPerson(browser, viewport);
    const desk = await newPerson(browser, DESK);
    const use = space(`machines/${machine.id}/use`);
    const start = member.getByRole("button", { name: "Start session" });
    try {
      await memberArea(member, "", person.account);
      await member.goto(use);
      await expect(ownText(member, NOT_GIVEN)).toBeVisible({ timeout: 15_000 });
      await expect(start).toBeDisabled();
      const forced = await memberSide.call<{ code: string }>("POST", `/member/machines/${machine.id}/sessions/start`, { digest: "" }, false);
      expect(forced.status, "the server refuses too").toBeGreaterThanOrEqual(400);
      expect(await sessionsOn(memberSide, machine)).toHaveLength(0);

      await staffConsole(desk, `machines?machine=${machine.id}`);
      const drawer = desk.getByRole("dialog", { name: machine.name });
      await drawer.getByRole("tab", { name: "Access", exact: true }).click();
      const give = drawer.getByRole("form", { name: "Give machine access" });
      await expect(give.getByRole("button", { name: "Give access" }), "someone has to be chosen").toBeDisabled();
      await give.getByLabel("Find members").fill(person.name);
      await give.getByRole("list", { name: "Matching members" }).getByRole("button", { name: `Add ${person.name}` }).click();
      await give.getByRole("button", { name: "Give access" }).click();
      const grant = drawer.getByRole("listitem").filter({ hasText: person.name });
      await expect(grant.getByRole("button", { name: /^Revoke/ })).toBeVisible({ timeout: 15_000 });

      await member.reload();
      await start.click();
      await expect(ownText(member, "Session running")).toBeVisible({ timeout: 15_000 });
      await expectNoSideScroll(member);

      // A second start from another phone, and somebody else at the same machine, are both refused.
      const colleague = await newMember(staff, "Impatient");
      const colleagueSide = await makeReadyToBorrow(staff, colleague);
      await staff.post(`/admin/makerspaces/${staff.makerspaceId}/machine-access`, { member_ids: [colleague.userId], machine_id: machine.id });
      for (const [side, code] of [[memberSide, "session_already_live"], [colleagueSide, "machine_in_use"]] as const) {
        const preview = await side.get<{ digest: string }>(`/member/machines/${machine.id}/session`);
        const second = await side.call<{ code: string }>("POST", `/member/machines/${machine.id}/sessions/start`, { digest: preview.digest }, false);
        expect(second.status).toBe(409);
        expect(second.body.code).toBe(code);
      }

      await member.getByRole("button", { name: "Stop session" }).click();
      await expect(ownText(member, /^Session stopped after .+ Its charge is in your payments\.$/)).toBeVisible({ timeout: 15_000 });
      const [session, ...others] = await sessionsOn(memberSide, machine);
      expect(others, "one session on this machine").toHaveLength(0);
      expect(session.charge_state).toBe("raised");
      const charges = rowsOf(await staff.get<{ results: Charge[] }>(`/admin/makerspace/${staff.makerspaceId}/payments`))
        .filter((row) => row.subject_type === "machine_session" && row.subject_id === session.id);
      expect(charges, "one session, one charge").toHaveLength(1);
      expect(Number(charges[0].amount), "2.00 for each minute").toBe(2 * session.minutes);
      expect(session.minutes).toBeGreaterThan(0);

      await staff.post(`/admin/machines/${machine.id}/set-status`, { status: "maintenance" });
      await member.reload();
      await expect(ownText(member, "This machine is down or under maintenance.")).toBeVisible({ timeout: 15_000 });
      await expect(start).toBeDisabled();
      await staff.post(`/admin/machines/${machine.id}/set-status`, { status: "idle" });
      await member.reload();
      await expect(start).toBeEnabled({ timeout: 15_000 });

      await grant.getByRole("button", { name: /^Revoke/ }).click();
      const revoke = desk.getByRole("dialog", { name: "Revoke machine access?" });
      await expect(revoke.getByRole("button", { name: "Revoke", exact: true }), "taking access away needs a reason").toBeDisabled();
      await revoke.getByLabel("Reason").fill("Skipped the safety briefing.");
      await revoke.getByRole("button", { name: "Revoke", exact: true }).click();
      await expect(revoke).toBeHidden({ timeout: 15_000 });
      await member.reload();
      await expect(ownText(member, NOT_GIVEN)).toBeVisible({ timeout: 15_000 });
      await expect(start).toBeDisabled();
    } finally {
      await member.context().close();
      await desk.context().close();
    }
  });
}

test("an instructor leads a supervised session and records who used the machine", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await ready(staff);
  const machine = await newMachine(staff, "Journey lathe", false);
  const trainer = await newMember(staff, unique("Trainer"));
  const trainee = await newMember(staff, unique("Trainee"));
  const trainerSide = await makeReadyToBorrow(staff, trainer);
  const traineeSide = await makeReadyToBorrow(staff, trainee);
  await staff.post(`/admin/makerspaces/${staff.makerspaceId}/machine-access`, { member_ids: [trainer.userId], machine_id: machine.id });
  const page = await newPerson(browser, PHONE);
  try {
    const refused = await traineeSide.call("POST", `/member/machines/${machine.id}/supervised-sessions`, {}, false);
    expect(refused.status, "someone without access cannot lead").toBe(403);

    await memberArea(page, "", trainer.account);
    await page.goto(space(`machines/${machine.id}/use`));
    await page.getByRole("link", { name: "Lead a supervised session" }).click();
    await page.getByRole("button", { name: "Open session" }).click();
    await expect(page.getByRole("heading", { name: `Supervised session on ${machine.name}` })).toBeVisible({ timeout: 15_000 });
    const again = await trainerSide.call<{ code: string }>("POST", `/member/machines/${machine.id}/supervised-sessions`, {}, false);
    expect(again.status, "one open session per machine").toBe(409);
    expect(again.body.code).toBe("machine_in_use");

    await page.getByRole("combobox", { name: "Supervisee" }).fill(trainee.name);
    await page.getByRole("option", { name: new RegExp(trainee.name) }).click();
    await page.getByRole("button", { name: "Add supervisee" }).click();
    await page.getByRole("button", { name: `Start use for ${trainee.name}` }).click();
    await expect(ownText(page, /^Using the machine since /)).toBeVisible({ timeout: 15_000 });
    await page.getByRole("button", { name: `End use for ${trainee.name}` }).click();
    await expect(ownText(page, "1 use so far")).toBeVisible({ timeout: 15_000 });
    // Closing with a use still open is not refused: the screen says it ends that use, and it must.
    await page.getByRole("button", { name: `Start use for ${trainee.name}` }).click();
    await expect(ownText(page, /^Using the machine since /)).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(page);
    await page.getByRole("button", { name: "Close session" }).click();
    const close = page.getByRole("dialog", { name: "Close this supervised session?" });
    await expect(ownText(close, "Every use still in progress ends now, and supervisees can no longer use the machine under this session.")).toBeVisible();
    await close.getByRole("button", { name: "Close session" }).click();
    await expect(ownText(page, "Closed", { exact: true })).toBeVisible({ timeout: 15_000 });

    const row = rowsOf(await trainerSide.get<Supervised[] | { results: Supervised[] }>(`/member/makerspaces/${staff.makerspaceId}/supervised-sessions`))
      .find((item) => item.machine === machine.id);
    expect(row, "the session is on record").toBeTruthy();
    expect(row!.is_open).toBe(false);
    expect(row!.instructor_name).toBe(trainer.name);
    const record = await trainerSide.get<{ participants: { name: string }[]; uses: { user: number; ended_at: string | null }[] }>(
      `/member/supervised-sessions/${row!.id}`);
    expect(record.participants.map((item) => item.name)).toContain(trainee.name);
    expect(record.uses).toHaveLength(2);
    expect(record.uses.every((item) => item.user === trainee.userId && item.ended_at), "both uses are the trainee's and ended").toBe(true);
  } finally { await page.context().close(); }
});

test("a machine manager cannot give access, and each switch takes away only its own part", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  await ready(staff);
  const machine = await newMachine(staff, "Journey drill");
  const person = await newMember(staff, "Driller");
  const memberSide = await makeReadyToBorrow(staff, person);
  const manager = await StaffApi.open(request, (await newMachineManager(request, staff, "Workshop", machine.typeId)).account);
  const granted = await manager.call("POST", `/admin/makerspaces/${staff.makerspaceId}/machine-access`,
    { member_ids: [person.userId], machine_id: machine.id }, false);
  expect(granted.status, "access is given by a space manager only").toBe(403);
  const page = await newPerson(browser, PHONE);
  try {
    await memberArea(page, "", person.account);
    await withFeaturesOff(staff, ["charges.machines"], async () => {
      await page.goto(space(`machines/${machine.id}/use`));
      await expect(ownText(page, "Free to use")).toBeVisible({ timeout: 15_000 });
      await page.getByRole("button", { name: "Start session" }).click();
      await page.getByRole("button", { name: "Stop session" }).click();
      await expect(ownText(page, /^Session stopped after/)).toBeVisible({ timeout: 15_000 });
      const [session] = await sessionsOn(memberSide, machine);
      expect(session.payment, "nothing is owed").toBeNull();
    });
    await withFeaturesOff(staff, ["machines.supervised_sessions"], async () => {
      await page.goto(space(`machines/${machine.id}/supervise`));
      await expect(ownText(page, "Supervised sessions aren't offered here. Ask staff if you think they should be.")).toBeVisible({ timeout: 15_000 });
      const off = await memberSide.call("POST", `/member/machines/${machine.id}/supervised-sessions`, {}, false);
      expect(off.status).toBe(404);
    });
    await withFeaturesOff(staff, ["machines.sessions"], async () => {
      await page.goto(space(`machines/${machine.id}/use`));
      await expect(ownText(page, "This machine isn't available for sessions here. Ask staff if you think it should be.")).toBeVisible({ timeout: 15_000 });
    });
    await withModuleOff(staff, "machines", async () => {
      await expectOff(await memberApi(request, person.account), `/member/machines/${machine.id}/session`);
      await page.reload();
      await expect(ownText(page, "This machine isn't available for sessions here. Ask staff if you think it should be.")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Start session" })).toHaveCount(0);
    });
  } finally { await page.context().close(); }
});
