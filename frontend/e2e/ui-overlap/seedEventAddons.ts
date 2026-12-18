import { readFileSync } from "node:fs";
import { expect } from "@playwright/test";
import { EVIDENCE_FIXTURE } from "../helpers";
import { isoIn, publishedEvent, registerByApi, unique, type StaffApi } from "../r2";
import { programmeLabels } from "./fixtureLabels";
import { ensureRecentAuthentication } from "./seedResources";

type Versioned = { id: number; version: number };

export async function seedStageForms(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events");
  const event = await publishedEvent(staff, unique("Overlap stage forms"));
  const base = `/admin/events/${event.id}/stage-forms`;
  const { body: form } = await staff.command<Versioned & { form_id: string }>(`${base}/`, 0, {
    settings: { title: programmeLabels.stage, slug: "overlap-checklist", stage: "accepted_rsvp", activation_point: "accepted",
      due_mode: "after_trigger", due_after_seconds: 86_400, reminder_offsets: [], lock_on_next_stage: false },
  });
  const { body: configured } = await staff.command<Versioned>(`${base}/${form.id}/`, form.version, {
    settings: {},
    schema: { schema_version: 2, form_id: form.form_id, revision: 1,
      questions: [{ id: "arrival", type: "short_text", label: "Arrival plans", required: true }] },
  }, "PATCH");
  const { body: published } = await staff.command<Versioned>(`${base}/${form.id}/publish/`, configured.version);
  await registerByApi(member, event);
  const own = `/member/makerspaces/${staff.makerspaceId}/events/${event.id}`;
  const { results } = await member.get<{ results: { stage_form_id: number; response_id: number | null }[] }>(`${own}/stage-forms/`);
  let responseId = results.find(row => row.stage_form_id === form.id)?.response_id;
  if (!responseId) {
    const { body: draft } = await member.command<{ response_id: number }>(
      `${own}/stage-forms/${form.id}/draft/`, published.version,
    );
    responseId = draft.response_id;
  }
  return { stageEventId: event.id, stageFormId: form.id, stageResponseId: responseId };
}

export async function seedCertificate(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events");
  const event = await publishedEvent(staff, unique("Overlap certificate workshop"));
  const { registration_id: registrationId } = await registerByApi(member, event) as { registration_id?: number };
  expect(registrationId).toBeGreaterThan(0);
  await staff.post(`/admin/event-registrations/${registrationId}/mark-attended/`, { source: "online" });
  const base = `/admin/events/${event.id}/certificates`;
  const eligibility = await staff.get<{ event_version: number; eligible_count: number }>(`${base}/eligibility/`);
  expect(eligibility.eligible_count).toBe(1);
  const { body: batch } = await staff.command<Versioned>(`${base}/bulk/`, eligibility.event_version, {
    all_attended: true, confirmed_count: 1, publish_event_details: true,
  });
  await expect.poll(async () => (await staff.get<{ state: string }>(`${base}/batches/${batch.id}/`)).state,
    { timeout: 45_000 }).toBe("completed");
  const wallet = await member.get<{ event_id: number; serial: string; verifiable: boolean }[]>(
    `/member/makerspaces/${staff.makerspaceId}/certificates/`,
  );
  const certificate = wallet.find(row => row.event_id === event.id);
  expect(certificate?.verifiable).toBe(true);
  return { verificationId: certificate!.serial };
}

type ClaimDraft = Versioned & { uuid: string };
type Travel = { admin: string; own: string; poolVersion: number; endsAt: string; travelEventId: number };
const amountMinor = 1500;
const currency = "USD";

export async function seedTravel(staff: StaffApi, member: StaffApi): Promise<Travel> {
  await staff.installModules("events", "event_reimbursements");
  await staff.enableFeatures("events.staff_claims", "finance.ledger");
  await ensureRecentAuthentication(staff);
  // Registration stays open until the short disposable event ends. Claim drafts open afterwards.
  const endsAt = new Date(Date.now() + 45_000).toISOString();
  const event = await publishedEvent(staff, unique("Overlap travel workshop"), {
    starts_at: isoIn(-1), ends_at: endsAt, registration_cutoff_lead_minutes: null,
  });
  const { registration_id: registration } = await registerByApi(member, event) as { registration_id?: number };
  const admin = `/admin/events/${event.id}/reimbursements`;
  const own = `/member/makerspaces/${staff.makerspaceId}/events/${event.id}/reimbursement`;
  const poolVersion = await openTravelPolicy(staff, admin);
  const { body: request } = await staff.command<Versioned>(`${admin}/staff-claims/`, 0, {
    beneficiary_registration_id: registration, category: "rail", amount_minor: amountMinor, currency,
  });
  const { body: offer } = await staff.command<{ award_version: number }>(`${admin}/requests/${request.id}/decide/`, request.version, {
    expected_award_version: null, expected_pool_version: poolVersion,
    outcome: "award", amount_minor: amountMinor, currency, reason_code: "need_based",
  });
  const { body: award } = await member.command<{ pool_version: number }>(`${own}/award/accept/`, offer.award_version, { award_revision: 1 });
  return { admin, own, poolVersion: award.pool_version, endsAt, travelEventId: event.id };
}

async function openTravelPolicy(staff: StaffApi, admin: string) {
  const { body: programme } = await staff.command<Versioned & { pool_id: number; pool_version: number }>(
    `${admin}/programme/`, 0, { currency, initial_total_minor: 100_000, initial_settings: {
      attendance_required: false, allowed_categories: ["rail"], claim_due_at: isoIn(168),
    } },
  );
  const { body: configured } = await staff.command<{ pool_version: number }>(`${admin}/programme/`, programme.version, {
    policy_revision: 1, settings: { enabled: true }, pool_id: programme.pool_id,
    expected_pool_version: programme.pool_version, budget_delta_minor: 0, reason_code: "approved",
  }, "PATCH");
  return configured.pool_version;
}

export async function seedTravelRequest(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events", "event_reimbursements");
  await staff.enableFeatures("finance.ledger");
  await ensureRecentAuthentication(staff);
  const event = await publishedEvent(staff, unique("Overlap travel application"));
  await registerByApi(member, event);
  await openTravelPolicy(staff, `/admin/events/${event.id}/reimbursements`);
  await member.command(`/member/makerspaces/${staff.makerspaceId}/events/${event.id}/reimbursement/`, 0);
  return { travelEventId: event.id };
}

export async function seedTravelClaim(member: StaffApi, travel: Travel) {
  await expect.poll(() => Date.now(), { timeout: 50_000 }).toBeGreaterThanOrEqual(Date.parse(travel.endsAt));
  const { body: claim } = await member.command<ClaimDraft>(`${travel.own}/claim/`, 0, { lines: [] }, "PUT");
  expect(claim.id).toBeGreaterThan(0);
  return claim;
}

export async function seedPayout(staff: StaffApi, member: StaffApi, travel: Travel, claim: ClaimDraft) {
  const receipt = await uploadReceipt(member, travel.own, claim.uuid);
  const lineId = crypto.randomUUID();
  const date = new Date(Date.parse(travel.endsAt) - 86_400_000).toISOString().slice(0, 10);
  const { body: draft } = await member.command<ClaimDraft>(`${travel.own}/claim/`, claim.version, {
    lines: [{ line_uuid: lineId, category: "rail", vendor: "Workshop rail", traveller: "Workshop participant",
      description: "Train to the workshop", expense_date: date, original_amount_minor: amountMinor,
      original_currency: currency, fx_rate: "1", rate_date: date, rate_source: "receipt",
      route: { mode: "rail", origin: "Central station", destination: "Workshop station" },
      receipt: { asset_id: receipt.asset_id, generation: receipt.generation, sha256: receipt.sha256, receipt_total_minor: amountMinor } }],
  }, "PUT");
  const { body: submitted } = await member.command<Versioned & { claim_revision_id: number }>(
    `${travel.own}/claim/submit/`, draft.version, { current_revision: null },
  );
  await ensureRecentAuthentication(staff);
  const { body: decision } = await staff.command<{ obligation_id: string }>(
    `${travel.admin}/claims/${claim.id}/review/`, submitted.version, {
      mode: "decide", claim_revision_id: submitted.claim_revision_id,
      expected_pool_version: travel.poolVersion, expected_decision_sequence: 0, expected_obligation_version: null,
      outcome: "partially_approved", eligibility_revision: 0, reason_code: "policy_cap",
      line_decisions: [{ line_uuid: lineId, approved_minor: amountMinor / 2, reason_code: "policy_cap" }],
    },
  );
  expect(decision.obligation_id).toBeTruthy();
  return { obligationId: decision.obligation_id, travelEventId: travel.travelEventId };
}

type Receipt = { asset_id: number; generation: number; version: number; state: string; sha256: string };
async function uploadReceipt(member: StaffApi, own: string, claimUuid: string) {
  const bytes = readFileSync(EVIDENCE_FIXTURE);
  const filename = "travel-receipt.jpg";
  const mime = "image/jpeg";
  const { body: staged } = await member.command<Receipt & {
    upload: { method: string; url: string; headers?: Record<string, string>; fields?: Record<string, string> };
  }>(`${own}/receipt-files/`, 0, { claim_uuid: claimUuid, question_id: "receipt", filename, bytes: bytes.length, mime });
  const { upload } = staged;
  const response = upload.method === "PUT"
    ? await member.request.put(upload.url, { data: bytes, headers: { ...upload.headers, "Content-Type": mime } })
    : await member.request.post(upload.url, { multipart: { ...upload.fields, file: { name: filename, mimeType: mime, buffer: bytes } } });
  expect(response.ok(), `travel receipt upload returned ${response.status()}`).toBe(true);
  const path = `${own}/receipt-files/${staged.asset_id}/`;
  const uploaded = await member.get<Receipt>(path);
  await member.command(`${path}complete/`, uploaded.version, { generation: staged.generation });
  let receipt = uploaded;
  await expect.poll(async () => {
    receipt = await member.get<Receipt>(path);
    return receipt.state;
  }, { timeout: 45_000 }).toBe("ready");
  return receipt;
}
