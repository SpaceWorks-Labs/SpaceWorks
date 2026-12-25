import { expect, test, type Page } from "@playwright/test";

import {
  E2E_PHONE, StaffApi, isoIn, memberApi, publishedEvent, rowsOf, staffConsole, unique, type EventRow,
} from "../r2";
import { DESK, PHONE, expectNoSideScroll, expectPlainWords, newMember, withFeaturesOff, type Person } from "./support-a";
import { memberPage, space } from "./support-b";
import { ownText, alerts } from "../helpers";

// J21, a hackathon on the day: a mentor helps a team, judges compare projects pair by pair, staff close and finalize, the
// members vote, and the prize is recorded and taken back. Applying and accepting an offer in the browser is
// r2-hackathon.spec.ts (L21a), which also moves the showcase finalists forward (L21b).

type Versioned = { id: number; version: number };
type Team = { person: Person; api: StaffApi; team: Versioned; title: string };
type Payout = { id: number; kind: string; amount: string; prize_name: string };

test.setTimeout(420_000);

/** An open hackathon with one finished, publicly shown project per member. */
async function hackathon(staff: StaffApi, people: { person: Person; api: StaffApi }[]) {
  const event = await publishedEvent(staff, unique("Canal build weekend"), {}, 10);
  const admin = `/admin/events/${event.id}`;
  const own = `/member/makerspaces/${staff.makerspaceId}/events/${event.id}`;
  const config = await staff.get<Versioned>(`${admin}/hackathon/`);
  await staff.command(`${admin}/hackathon/`, config.version, {
    enabled: true, review_mode: "auto", team_mode: "individual_then_team", team_min: 1, team_max: 4, rsvp_days: 3,
    application_opens_at: isoIn(-3), application_closes_at: isoIn(72), team_lock_at: isoIn(96),
    submission_opens_at: isoIn(-2), submission_deadline: isoIn(120), coc_body: "Be kind and share the tools.",
  }, "PATCH");
  const teams: Team[] = [];
  const snapshots: number[] = [];
  for (const [index, { person, api }] of people.entries()) {
    const applied = await api.command<Versioned>(`${own}/application/submit/`, 0, { phone: E2E_PHONE, coc: { revision: 1, accepted: true } });
    const accepted = await api.command<{ registration_id: number }>(`${own}/application/rsvp/`, applied.body.version, { decision: "accept" });
    await staff.post(`/admin/event-registrations/${accepted.body.registration_id}/mark-attended/`, { source: "online" });
    const { body: team } = await api.command<Versioned>(`${own}/teams/`, 0, { name: unique(`Crew ${index + 1}`) });
    const title = unique(["Canal loom", "Bridge lamp", "Tide clock"][index]);
    const project = `${own}/teams/${team.id}/submission/`;
    const { body: draft } = await api.command<Versioned>(project, 0, {
      title, tagline: "Built in one weekend.", problem: "The canal is quiet at night.", description: `How we made the ${title}.`,
      ai_declaration: { used: false, details: "" }, reuse_declaration: { used: false, details: "" },
      links: [{ kind: "demo", url: "https://example.org/demo" }],
    }, "PATCH");
    const { body: sent } = await api.command<Versioned & { snapshot_id: number }>(`${project}submit/`, draft.version);
    await staff.command(`${admin}/submissions/${sent.id}/triage/`, sent.version, { triage: "eligible", reason: "Complete." });
    await api.command(`${own}/teams/${team.id}/gallery-consent/grant/`, 0, { snapshot_id: sent.snapshot_id, metadata_public: true, consent: true });
    snapshots.push(sent.snapshot_id);
    teams.push({ person, api, team, title });
  }
  await staff.command(`${admin}/gallery/publish/`, 0, { snapshot_ids: snapshots });
  return { event, admin, own, teams };
}

async function appoint(staff: StaffApi, admin: string, person: Person, role: "judge" | "mentor") {
  const { body: assignment } = await staff.command<Versioned>(`${admin}/roles/`, 0, { role, member_id: person.userId });
  const { body } = await staff.command<{ state: string }>(`${admin}/roles/${assignment.id}/approve/`, assignment.version);
  expect(body.state).toBe("approved");
  return assignment.id;
}

const programme = (event: EventRow, path: string) => space(`events/${event.public_token}/programme/${path}`);
const now = (desk: Page) => desk.getByRole("article", { name: /^Now: / });
/** The project on the desk, or "" while the judge has none: after each choice the next one is asked for. */
const shownTitle = async (desk: Page) => await now(desk).count() ? ((await now(desk).getAttribute("aria-label")) ?? "").replace("Now: ", "") : "";
const finished = (desk: Page) => ownText(desk, "You have compared every project available to you");

/** Presses a choice on the judge's desk and waits until the desk shows something else. */
async function choose(desk: Page, name: RegExp) {
  const before = await shownTitle(desk);
  await desk.getByRole("button", { name }).click();
  await expect.poll(async () => await finished(desk).isVisible() || await shownTitle(desk) !== before, { message: "the desk moves on", timeout: 15_000 }).toBe(true);
}

test("mentor help, pairwise judging, the members' vote and the prize", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.hackathons", "events.mentoring", "events.project_gallery", "events.pairwise_judging",
    "events.peoples_choice", "events.prize_payouts"]);
  const makers = [];
  for (const label of ["Ada", "Ben", "Cleo"]) {
    const person = await newMember(staff, label);
    makers.push({ person, api: await memberApi(request, person.account) });
  }
  const steady = await newMember(staff, "Steady");
  const conflicted = await newMember(staff, "Conflicted");
  const { event, admin, own, teams } = await hackathon(staff, makers);
  await appoint(staff, admin, steady, "judge");
  await appoint(staff, admin, conflicted, "judge");
  const mentorId = await appoint(staff, admin, conflicted, "mentor");
  await staff.command(`${admin}/help-types/`, 0, { key: "soldering", label: "Soldering" });
  await staff.command(`${admin}/prizes/`, 0, { name: "Neighbours' prize", amount_per_winner: "50.00", award_count: 1 });

  await page.setViewportSize(DESK);
  const ada = await memberPage(browser, teams[0].person, "", PHONE);
  const secondDesk = await memberPage(browser, conflicted, "", DESK);

  await test.step("a team asks for help; a mentor takes it and resolves it", async () => {
    await ada.goto(programme(event, "help"));
    await ada.getByRole("combobox", { name: "Team", exact: true }).selectOption(String(teams[0].team.id));
    await ada.getByLabel("Help category").selectOption({ label: "Soldering" });
    await ada.getByLabel("What do you need help with?").fill("The lamp flickers.");
    await ada.getByRole("button", { name: "Request help" }).click();
    await expect(ownText(ada, "Request sent. A mentor will come to you.")).toBeVisible();
    await expectNoSideScroll(ada);

    await secondDesk.goto(programme(event, `mentor-desk/${mentorId}`));
    await secondDesk.getByRole("button", { name: "Claim request" }).click();
    await secondDesk.getByRole("button", { name: "Open request" }).click();
    await expect(ownText(secondDesk, "The lamp flickers.")).toBeVisible();
    await secondDesk.getByLabel("Resolution note").fill("A cold joint, now fixed.");
    await secondDesk.getByRole("button", { name: "Resolve request" }).click();
    await expect.poll(async () => (await teams[0].api.get<{ results: { state: string }[] }>(`${own}/help/`)).results.map((row) => row.state))
      .toEqual(["resolved"]);
  });

  const round = (await staff.command<Versioned>(`${admin}/judging-rounds/`, 0, {
    key: "main", mode: "pairwise", min_reviews: 1, guidance: "Which one would you use tomorrow?" })).body;
  await staffConsole(page, `events?event=${event.id}&eventTab=judging`);
  const judging = page.getByRole("region", { name: "Hackathon judging" });
  const rounds = `${admin}/judging-rounds/${round.id}`;
  await test.step("staff open the round", async () => {
    await judging.getByRole("button", { name: "Open and freeze rubric" }).click();
    await page.getByRole("dialog", { name: "Freeze this judging rubric?" }).getByRole("button", { name: "Confirm" }).click();
    await expect(judging.getByRole("button", { name: "Close comparisons" })).toBeVisible({ timeout: 15_000 });
  });

  await test.step("one judge compares every project", async () => {
    const desk = await memberPage(browser, steady, "", DESK);
    await desk.goto(programme(event, "judge"));
    // Opening the round put a first project on every judge's desk; it is only viewed.
    await expect(now(desk)).toBeVisible({ timeout: 15_000 });
    const seen = new Set([await shownTitle(desk)]);
    await choose(desk, /^Next project/);
    seen.add(await shownTitle(desk));
    await choose(desk, /^Now is better/);
    await choose(desk, /^Show my next project/);
    seen.add(await shownTitle(desk));
    await choose(desk, /^Before was better/);
    await expect(finished(desk)).toBeVisible();
    expect([...seen].sort()).toEqual(teams.map((team) => team.title).sort());
    await desk.close();
  });

  await test.step("the other declares a conflict and skips one; neither project comes back", async () => {
    await secondDesk.goto(programme(event, "judge"));
    await expect(now(secondDesk)).toBeVisible({ timeout: 15_000 });
    const recused = await shownTitle(secondDesk);
    await ownText(secondDesk, "More: declare a conflict").click();
    const declare = secondDesk.getByRole("button", { name: "Declare conflict and recuse" });
    await expect(declare).toBeDisabled();
    await secondDesk.getByLabel("Private reason").first().fill("My sister is on this team.");
    await choose(secondDesk, /^Declare conflict and recuse$/);
    await expect(secondDesk.getByRole("article", { name: new RegExp(`: ${recused}$`) })).toHaveCount(0);
    if (!await now(secondDesk).count()) await choose(secondDesk, /^Show my next project/);
    const skipped = await shownTitle(secondDesk);
    expect(skipped).not.toBe(recused);
    await choose(secondDesk, /^Can't judge this one/);
    for (let step = 0; step < 6 && !await finished(secondDesk).isVisible(); step += 1) {
      if (await now(secondDesk).count()) expect([recused, skipped]).not.toContain(await shownTitle(secondDesk));
      await choose(secondDesk, /^(Show my next project|Next project|Now is better)/);
    }
    await expect(finished(secondDesk)).toBeVisible();
    await secondDesk.reload();
    await expect(finished(secondDesk)).toBeVisible({ timeout: 15_000 });
    await expect(secondDesk.getByRole("article", { name: new RegExp(`: ${recused}$`) })).toHaveCount(0);
    const judge = await memberApi(request, conflicted.account);
    const others = await judge.call("GET", `${rounds}/pairwise/standings/`, undefined, false);
    expect([403, 404], "a judge cannot read everybody's comparisons").toContain(others.status);
  });

  await test.step("staff close and finalize; after that nothing can be compared", async () => {
    await page.reload();
    await judging.getByRole("button", { name: "Close comparisons" }).click();
    await page.getByRole("dialog", { name: "Close scoring?" }).getByRole("button", { name: "Confirm" }).click();
    const finalize = judging.getByRole("button", { name: "Finalize round" });
    await expect(finalize).toBeVisible({ timeout: 15_000 });
    if (await finalize.isDisabled()) {
      await judging.getByLabel("Coverage exception reason (only if needed)").fill("Two judges on three projects, agreed by the hosts.");
    }
    await finalize.click();
    await page.getByRole("dialog", { name: "Finalize this round?" }).getByRole("button", { name: "Confirm" }).click();
    await expect(judging.getByText("Finalized", { exact: true })).toBeVisible({ timeout: 15_000 });
    const judge = await memberApi(request, steady.account);
    const late = await judge.command(`${rounds}/pairwise/next/`, 0, {}, "POST", false);
    expect(late.status, "a finalized round takes no more comparisons").toBeGreaterThanOrEqual(400);
  });

  const choice = page.getByRole("region", { name: "People's choice", exact: true });
  await test.step("staff open the members' vote with a prize", async () => {
    await choice.getByRole("checkbox", { name: "Run a People’s choice vote for this event" }).check();
    await choice.getByLabel("Prize (optional)").selectOption({ label: "Neighbours' prize" });
    await choice.getByRole("button", { name: "Save People’s choice" }).click();
    await expect(choice.getByText("Voting open", { exact: true })).toBeVisible({ timeout: 15_000 });
  });

  await test.step("a member cannot vote for their own team, votes, and moves the vote once", async () => {
    await ada.goto(space(`events/${event.public_token}/gallery`));
    await expect(ownText(ada, "Your team’s project")).toHaveCount(1, { timeout: 15_000 });
    await expect(ada.getByRole("button", { name: `Vote for ${teams[0].title}` })).toHaveCount(0);
    await ada.getByRole("button", { name: `Vote for ${teams[1].title}` }).click();
    await expect(ada.getByRole("button", { name: `Your vote for ${teams[1].title}` })).toBeVisible();
    await ada.getByRole("button", { name: `Move my vote here for ${teams[2].title}` }).click();
    await expect(ada.getByRole("button", { name: `Your vote for ${teams[2].title}` })).toBeVisible();
    await expectNoSideScroll(ada);
    await secondDesk.goto(space(`events/${event.public_token}/gallery`));
    await secondDesk.getByRole("button", { name: `Vote for ${teams[1].title}` }).click();
    await expect(secondDesk.getByRole("button", { name: `Your vote for ${teams[1].title}` })).toBeVisible();
  });

  await test.step("staff see two ballots, void one with a reason, close and publish", async () => {
    await page.reload();
    await expect(choice.getByText("2 ballots counted.")).toBeVisible({ timeout: 15_000 });
    const ballots = page.getByRole("region", { name: "People's choice ballots" });
    await expect(ballots.getByText("Changed their vote")).toHaveCount(1);
    const theirs = ballots.getByRole("listitem").filter({ hasText: "Conflicted" });
    await theirs.getByLabel("Reason for voiding").fill("Voted from a shared account.");
    await theirs.getByRole("button", { name: /^Void ballot/ }).click();
    await page.getByRole("dialog", { name: "Void this ballot?" }).getByRole("button", { name: "Void ballot" }).click();
    await expect(theirs.getByText("Reason: Voted from a shared account.")).toBeVisible({ timeout: 15_000 });
    await expect(choice.getByText("1 ballot counted.")).toBeVisible();
    await secondDesk.reload();
    await expect(ownText(secondDesk, /The organisers voided your vote, so you cannot vote again\./)).toBeVisible({ timeout: 15_000 });
    await expect(secondDesk.getByRole("button", { name: `Vote for ${teams[2].title}` })).toBeDisabled();

    await choice.getByLabel(/^Voting closes/).fill(`${new Date(Date.now() - 86_400_000).toISOString().slice(0, 10)}T12:00`);
    await choice.getByRole("button", { name: "Save People’s choice" }).click();
    await choice.getByRole("button", { name: "Publish People’s choice" }).click();
    await page.getByRole("dialog", { name: "Publish People’s choice?" }).getByRole("button", { name: "Publish award" }).click();
    await expect(ownText(choice, "Published. The settings and ballots are final.")).toBeVisible({ timeout: 15_000 });
    await ada.reload();
    await expect(ada.getByRole("region", { name: "People's choice award" })).toContainText(teams[2].title, { timeout: 15_000 });
  });

  const payouts = () => staff.get<{ results: Payout[] }>(`${admin}/prize-payouts/`).then(rowsOf);
  await test.step("the prize is recorded as paid, then reversed with a reason", async () => {
    const pay = page.getByRole("region", { name: "People's choice prize payout" });
    await pay.getByLabel("Winner").selectOption({ label: `Neighbours' prize · ${teams[2].title}` });
    await pay.getByLabel("Method").selectOption({ label: "Cash" });
    await expect(pay.getByRole("button", { name: "Record payout" }), "a payout needs its reference").toBeDisabled();
    await pay.getByLabel(/^Reference/).fill("Envelope 7");
    await pay.getByRole("button", { name: "Record payout" }).click();
    await expect.poll(async () => (await payouts()).map((row) => row.amount)).toEqual(["50.00"]);
    const paid = page.getByRole("region", { name: "Prize payouts" });
    await paid.getByLabel("Reason for reversing").fill("Given to the wrong team.");
    await paid.getByRole("button", { name: /^Reverse payout/ }).click();
    await page.getByRole("dialog", { name: "Reverse this payout?" }).getByRole("button", { name: "Reverse payout" }).click();
    await expect(paid.getByText("Reversal", { exact: true })).toBeVisible({ timeout: 15_000 });
    expect(await payouts(), "the first record stays beside its reversal").toHaveLength(2);
  });

  await test.step("a project cannot be handed in after the deadline", async () => {
    const config = await staff.get<Versioned>(`${admin}/hackathon/`);
    await staff.command(`${admin}/hackathon/`, config.version, { submission_deadline: isoIn(-1) }, "PATCH");
    const project = `${own}/teams/${teams[0].team.id}/submission/`;
    const current = await teams[0].api.get<Versioned>(project);
    const late = await teams[0].api.command<{ detail?: string }>(`${project}submit/`, current.version, {}, "POST", false);
    expect(late.status).toBeGreaterThanOrEqual(400);
    await ada.goto(programme(event, "project"));
    await expect(ada.getByText(teams[0].title).first()).toBeVisible({ timeout: 15_000 });
    const submit = ada.getByRole("button", { name: /^Submit/ });
    if (await submit.count() && await submit.first().isEnabled()) {
      await submit.first().click();
      await expectPlainWords(alerts(ada).first());
    }
  });
  await ada.close();
  await secondDesk.close();

  await test.step("each switch off hides its part and keeps the rest", async () => {
    await withFeaturesOff(staff, ["events.pairwise_judging"], async () => {
      await staffConsole(page, `events?event=${event.id}&eventTab=judging`);
      await expect(ownText(judging, /^Pairwise judging is switched off for this space\./)).toBeVisible({ timeout: 15_000 });
    });
    await withFeaturesOff(staff, ["events.peoples_choice"], async () => {
      await page.reload();
      // The payouts stand in the same block as the vote, so once they show, the vote would show too.
      await expect(page.getByRole("region", { name: "Prize payouts" })).toBeVisible({ timeout: 15_000 });
      await expect(choice).toHaveCount(0);
    });
    await withFeaturesOff(staff, ["events.hackathons"], async () => {
      await staffConsole(page, `events?event=${event.id}&eventTab=judging`);
      await expect(page.getByRole("heading", { name: event.title }).first()).toBeVisible({ timeout: 15_000 });
      await expect(judging).toHaveCount(0);
    });
  });
});
