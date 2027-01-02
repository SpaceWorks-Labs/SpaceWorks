import { expect } from "@playwright/test";
import { E2E_PHONE, isoIn, publishedEvent, unique, type StaffApi } from "../r2";
import { programmeLabels } from "./fixtureLabels";

type Versioned = { id: number; version: number };
const anchors = { 1: "Weak", 2: "Fair", 3: "Good", 4: "Strong", 5: "Outstanding" };

export async function seedProgramme(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events", "membership");
  await staff.enableFeatures("events.hackathons", "events.mentoring", "events.volunteering", "events.project_gallery");
  const event = await publishedEvent(staff, unique("Overlap hackathon"), {}, 10);
  const admin = `/admin/events/${event.id}`;
  const own = `/member/makerspaces/${staff.makerspaceId}/events/${event.id}`;
  const config = await staff.get<Versioned>(`${admin}/hackathon/`);
  await staff.command(`${admin}/hackathon/`, config.version, {
    enabled: true, review_mode: "auto", team_mode: "individual_then_team", finder_enabled: true,
    team_min: 1, team_max: 4, rsvp_days: 3,
    application_opens_at: isoIn(-3), application_closes_at: isoIn(72),
    team_lock_at: isoIn(96), submission_opens_at: isoIn(-2), submission_deadline: isoIn(120),
    coc_body: "Respect other workshop participants and shared equipment.",
  }, "PATCH");
  const app = await member.command<Versioned & { state: string }>(`${own}/application/submit/`, 0, {
    phone: E2E_PHONE, coc: { revision: 1, accepted: true },
  });
  expect(app.body.state).toBe("offered");
  const accepted = await member.command<{ state: string; registration_id: number }>(
    `${own}/application/rsvp/`, app.body.version, { decision: "accept" },
  );
  expect(accepted.body.state).toBe("confirmed");
  await staff.post(`/admin/event-registrations/${accepted.body.registration_id}/mark-attended/`, { source: "online" });
  const { body: team } = await member.command<Versioned>(`${own}/teams/`, 0, {
    name: programmeLabels.team, seeking_members: true, finder_intro: "Make a workshop prototype together.",
  });
  const { body: invite } = await member.command<{ token: string; team_version: number }>(`${own}/teams/${team.id}/invite/`, team.version);
  return {
    event, admin, own, team,
    values: { programmeToken: event.public_token, overlapTeamId: team.id, teamInviteToken: invite.token, teamInviteVersion: invite.team_version },
  };
}

type Programme = Awaited<ReturnType<typeof seedProgramme>>;

export async function seedProgrammeSponsor(staff: StaffApi, { admin, event }: Programme) {
  const { body: track } = await staff.command<Versioned>(`${admin}/tracks/`, 0, { name: "Overlap sponsor track" });
  const label = "Overlap programme sponsor";
  const { status, body: sponsor } = await staff.command<Versioned>(`${admin}/sponsors/`, 0, {
    label, track_ids: [track.id],
  });
  expect(status).toBe(201);
  const { user } = await staff.membershipOf();
  const { body: assignment } = await staff.command<Versioned>(`${admin}/roles/`, 0, {
    role: "sponsor_rep", member_id: user.id, sponsor_id: sponsor.id, track_ids: [track.id],
  });
  const { body: approved } = await staff.command<Versioned & { state: string }>(
    `${admin}/roles/${assignment.id}/approve/`, assignment.version,
  );
  expect(approved.state).toBe("approved");
  return { sponsorId: sponsor.id, sponsorAssignmentId: assignment.id, sponsorEventId: event.id };
}

export async function seedContributors(staff: StaffApi, member: StaffApi, { admin, own, team }: Programme) {
  const { user } = await staff.membershipOf();
  const { body: posting } = await staff.command<Versioned>(`${admin}/volunteer-postings/`, 0, {
    role: "volunteer", title: programmeLabels.role, description: "Help participants find their workshop tables.",
    state: "open", visibility: "public", approval_required: true, opens_at: isoIn(-3), closes_at: isoIn(72),
  });
  const { body: application } = await member.command<Versioned>(`${own}/role-postings/${posting.id}/application/`, 0);
  await staff.command(`${admin}/shifts/`, 0, {
    posting_id: posting.id, kind: "volunteer", starts_at: isoIn(241), ends_at: isoIn(242),
    signup_deadline: isoIn(48), task: "Welcome desk", capacity: 4, state: "open",
  });
  const mentorId = await approveRole(staff, admin, user.id, "mentor");
  const judgeId = await approveRole(staff, admin, user.id, "judge");
  await staff.command(`${admin}/help-types/`, 0, { key: "workbench", label: "Workbench setup" });
  await member.command(`${own}/help/`, 0, { team_id: team.id, type_key: "workbench", summary: "Review workbench layout." });
  const { body: mentorPosting } = await staff.command<Versioned>(`${admin}/volunteer-postings/`, 0, {
    role: "mentor", title: "Workshop mentor", opens_at: isoIn(-3), closes_at: isoIn(72), state: "open", visibility: "public",
  });
  await staff.command(`${admin}/shifts/`, 0, {
    posting_id: mentorPosting.id, kind: "office_hours", mentor_assignment_id: mentorId,
    starts_at: isoIn(240), ends_at: isoIn(241), signup_deadline: isoIn(48), task: "Prototype feedback", capacity: 3, state: "open",
  });
  return { postingId: posting.id, roleApplicationId: application.id, mentorAssignmentId: mentorId, judgeAssignmentId: judgeId };
}

async function approveRole(staff: StaffApi, admin: string, memberId: number, role: "mentor" | "judge") {
  const { body: assignment } = await staff.command<Versioned>(`${admin}/roles/`, 0, { role, member_id: memberId });
  const { body } = await staff.command<Versioned & { state: string }>(
    `${admin}/roles/${assignment.id}/approve/`, assignment.version,
  );
  expect(body.state).toBe("approved");
  return assignment.id;
}

export async function seedGallery(staff: StaffApi, member: StaffApi, { admin, own, team, event }: Programme) {
  const project = `${own}/teams/${team.id}/submission/`;
  const { body: draft } = await member.command<Versioned>(project, 0, {
    title: programmeLabels.project, tagline: "A small fixture for the public gallery.",
    problem: "A workshop needs a repeatable setup.", description: "A modular workbench prototype.",
    ai_declaration: { used: false, details: "" }, reuse_declaration: { used: false, details: "" },
    links: [{ kind: "demo", url: "https://example.org/workbench" }],
  }, "PATCH");
  const { body: submission } = await member.command<Versioned & { snapshot_id: number }>(
    `${project}submit/`, draft.version,
  );
  await staff.command(`${admin}/submissions/${submission.id}/triage/`, submission.version, {
    triage: "eligible", reason: "Reviewed the disposable overlap project.",
  });
  await member.command(`${own}/teams/${team.id}/gallery-consent/grant/`, 0, {
    snapshot_id: submission.snapshot_id, metadata_public: true, consent: true,
  });
  await staff.command(`${admin}/gallery/publish/`, 0, { snapshot_ids: [submission.snapshot_id] });
  const gallery = await staff.get<{ results: { public_id: string; title: string }[] }>(
    `/public/event-programmes/${event.public_token}/gallery/`,
  );
  const entry = gallery.results.find(row => row.title === programmeLabels.project);
  expect(entry).toBeDefined();
  return { entryId: entry!.public_id };
}

export async function seedResults(staff: StaffApi, { admin }: Programme) {
  const { body: round } = await staff.command<Versioned>(`${admin}/judging-rounds/`, 0, {
    key: "overlap-round", mode: "weighted_1_5", min_reviews: 1,
    criteria: [{ key: "impact", label: "Impact", weight: "1.0000", anchors }],
  });
  const base = `${admin}/judging-rounds/${round.id}`;
  const { body: open } = await staff.command<Versioned>(`${base}/open/`, round.version);
  const { body: closed } = await staff.command<Versioned>(`${base}/close/`, open.version);
  await staff.command(`${base}/finalize/`, closed.version, {
    coverage_exception_reason: "This disposable workshop has no competitive scoring.",
  });
  const { body: results } = await staff.command<Versioned>(`${admin}/results/finalize/`, 0, {
    round_ids: [round.id], integrity_reviewed: true,
  });
  await staff.command(`${admin}/results/publish/`, results.version, { result_revision_id: results.id });
  return {};
}
