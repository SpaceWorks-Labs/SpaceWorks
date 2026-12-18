import { createHash, randomBytes } from "node:crypto";
import { expect, type APIRequestContext } from "@playwright/test";
import { SEED } from "../helpers";
import { E2E_PHONE, MANAGER, StaffApi, isoIn, memberApi, publishedEvent, registerByApi, rowsOf, unique, type Account } from "../r2";
import { resourceLabels } from "./fixtureLabels";

const { E2E_SUPERADMIN_USERNAME, E2E_SUPERADMIN_PASSWORD } = process.env;
export const platformCredentials = E2E_SUPERADMIN_USERNAME && E2E_SUPERADMIN_PASSWORD
  ? { username: E2E_SUPERADMIN_USERNAME, password: E2E_SUPERADMIN_PASSWORD }
  : SEED.overlap?.platform ?? { username: "", password: "" };
export const hasPlatformCredentials = Boolean(platformCredentials.username && platformCredentials.password);

export async function ensureRecentAuthentication(api: StaffApi, account = MANAGER) {
  if (!(await api.get<{ verified: boolean }>("/auth/reauth")).verified) await api.reauth(account);
}

export async function seedOrganization(request: APIRequestContext, staff: StaffApi) {
  const platform = await StaffApi.open(request, {
    ...platformCredentials, email: platformCredentials.username,
  });
  await ensureRecentAuthentication(platform, { ...platformCredentials, email: platformCredentials.username });
  await staff.installModules("events", "membership");
  await staff.enableFeatures("membership.id_programmes");
  const slug = `overlap-organizers-${staff.makerspaceId}`;
  type Organization = { id: number; slug: string };
  const existing = rowsOf(await platform.get<{ results: Organization[] }>(`/admin/organizations/?search=${slug}`))
    .find(row => row.slug === slug);
  const organization = existing ?? await platform.post<Organization>("/admin/organizations/", {
    name: resourceLabels.organization, slug, public_profile_enabled: true,
    description: "A makerspace workshop organizer for the overlap sweep.",
  });
  const base = `/admin/organizations/${organization.id}`;
  await platform.post(`${base}/makerspaces/`, { makerspace_id: staff.makerspaceId, relationship: "owner" });
  const invite = () => platform.post<{ token: string }>(`${base}/invitations/`, {
    governance_actions: ["manage_organization_profile", "manage_organization_members"],
    granted_actions: ["manage_events"],
  });
  const membership = await invite();
  await staff.post("/auth/organization-invitations/redeem/", { token: membership.token });
  const organizationInvite = await invite();
  const programmes = `${base}/id-programmes`;
  type Programme = { id: number; slug: string; name: string };
  const existingProgramme = (await staff.get<Programme[]>(programmes)).find(row => row.name === resourceLabels.idProgramme);
  const programme = existingProgramme ?? await staff.post<Programme>(programmes, {
    name: resourceLabels.idProgramme, makerspace_id: staff.makerspaceId,
  });
  await staff.patch(`/admin/id-programmes/${programme.id}`, { status: "active", registration_open: true });
  await publishedEvent(staff, unique("Overlap organized event"), { organization_ids: [organization.id] });
  return { organizationSlug: organization.slug, programmeSlug: programme.slug, organizationToken: organizationInvite.token };
}

export async function seedOauthConsent(staff: StaffApi, member: StaffApi) {
  await ensureRecentAuthentication(staff);
  const redirect = "https://overlap.example/callback";
  const app = await staff.post<{ client_id: string }>(`/admin/makerspace/${staff.makerspaceId}/oauth-apps`, {
    name: "Overlap calendar", client_type: "public", redirect_uris: [redirect], allowed_scopes: ["account:read"],
  });
  const challenge = createHash("sha256").update(randomBytes(32).toString("base64url")).digest("base64url");
  const query = new URLSearchParams({
    client_id: app.client_id, redirect_uri: redirect, response_type: "code", scope: "account:read",
    code_challenge: challenge, code_challenge_method: "S256", state: crypto.randomUUID(),
  });
  const preview = await member.get<{ app_name: string }>(`/auth/oauth/authorize?${query}`);
  expect(preview.app_name).toBe("Overlap calendar");
  return { oauthClientId: app.client_id, oauthChallenge: challenge, oauthState: query.get("state")! };
}

export async function seedEventWebsite(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events");
  await staff.enableFeatures("events.website", "events.offline_checkin");
  const event = await publishedEvent(staff, unique("Overlap event website"), { starts_at: isoIn(-1), ends_at: isoIn(6) });
  const base = `/admin/events/${event.id}`;
  const { starts_at, ends_at } = await staff.get<{ starts_at: string; ends_at: string }>(`${base}/`);
  const { revision } = await staff.get<{ revision: number }>(`${base}/website/`);
  const sessionSlug = "geometry-workshop";
  const speakerSlug = "overlap-speaker";
  const saved = await staff.put<{ revision: number }>(`${base}/website/`, {
    revision, section_enabled: { SCHEDULE: true, SPEAKERS: true },
    sections: [{ kind: "speaker", slug: speakerSlug, title: resourceLabels.speaker, body: "Workshop host", visibility: "published" }],
    sessions: [{ slug: sessionSlug, title: resourceLabels.session, starts_at, ends_at, speakers: [speakerSlug], visibility: "published" }],
  });
  await staff.post(`${base}/website/release/`, { revision: saved.revision, released: true });
  await registerByApi(member, event);
  const station = await staff.post<{ public_token: string; pin: string }>(`${base}/check-in/station/rotate/`);
  return { websiteEventToken: event.public_token, sessionSlug, speakerSlug,
    checkInToken: station.public_token, checkInPin: station.pin };
}

export async function seedMachineJob(staff: StaffApi, member: StaffApi) {
  await staff.installModules("machines", "machine_service", "membership", "presence");
  await staff.enableFeatures("machines.job_requests");
  const base = `/public/${SEED.slug}/machine-jobs`;
  const queues = await member.get<{ queue_id: number; name: string }[]>(`${base}/types`);
  const queue = queues.find(row => row.name === "E2E minute service queue");
  expect(queue, "the standard seed publishes the minute service queue").toBeDefined();

  const presence = `/public/${SEED.slug}/presence-sessions/current`;
  if (!(await member.get<{ active: boolean }>(presence)).active) {
    const { user } = await staff.membershipOf();
    await staff.post(`/admin/makerspace/${staff.makerspaceId}/presence-sessions/check-in`, {
      account_id: user.id, status: "visiting", duration_minutes: 60,
    });
  }

  const model = Buffer.alloc(134);
  model.writeUInt32LE(1, 80);
  model.writeFloatLE(1, 92);
  model.writeFloatLE(1, 108);
  model.writeFloatLE(1, 124);
  const uploadFixture = await member.post<{
    file_id: number;
    upload: { url: string; method?: string; headers?: Record<string, string>; fields?: Record<string, string> };
  }>(`${base}/uploads`, { queue_id: queue!.queue_id, filename: "triangle.stl", content_type: "model/stl", kind: "model" });
  const { upload } = uploadFixture;
  const response = upload.method === "PUT"
    ? await member.request.put(upload.url, { data: model, headers: upload.headers })
    : await member.request.post(upload.url, { multipart: {
      ...upload.fields, file: { name: "triangle.stl", mimeType: "model/stl", buffer: model },
    } });
  expect(response.ok(), `staged STL upload returned ${response.status()}`).toBe(true);
  const job = await member.post<{ id: number; public_token: string }>(base, {
    queue_id: queue!.queue_id, title: resourceLabels.machine, description: "Overlap sweep model",
    file_ids: [uploadFixture.file_id], copies: 1,
    acknowledgements: { pickup_policy: true, failure_policy: true, own_content: true },
  });
  return { jobId: job.id, jobToken: job.public_token };
}

export async function seedMemberCard(staff: StaffApi) {
  await staff.installModules("membership");
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  await staff.put(`${base}/member-card-settings`, {
    public_verify: true, email_on_issue: false, design_approval_required: false,
  });
  const { account, membershipId } = await createFixtureAccount(staff, "overlapcardholder");
  const holder = await memberApi(staff.request, account);
  const issuedCard = async () => (await holder.get<{ check_url: string; kind: string; makerspace_id: number }[]>("/member/cards"))
    .find(card => card.kind === "member_card" && card.makerspace_id === staff.makerspaceId);
  let check = await issuedCard();
  if (!check) {
    await staff.post(`${base}/member-cards/${membershipId}/issue`, { printed_name: "Overlap card holder" });
    check = await issuedCard();
  }
  expect(check?.check_url, "member wallet exposes the issued card verification link").toBeTruthy();
  return { cardToken: lastSegment(check!.check_url) };
}

export async function seedCampaign(staff: StaffApi) {
  await staff.enableFeatures("finance.donations", "charges.enabled", "charges.donations");
  const name = unique(resourceLabels.campaign);
  const campaign = await staff.post<{ slug: string }>(`/admin/makerspace/${staff.makerspaceId}/donations/campaigns`, {
    name, slug: name.toLowerCase().replaceAll(" ", "-"), description: "Tools for the next workshop.",
    kind: "campaign", goal_amount: "200.00", is_active: true, is_public: true,
  });
  return { campaignSlug: campaign.slug };
}

export async function seedPayLink(staff: StaffApi) {
  await staff.enableFeatures("finance.sponsors", "charges.enabled", "charges.donations", "billing.pay_links");
  const base = `/admin/makerspace/${staff.makerspaceId}`;
  const sponsor = await staff.post<{ id: number }>(`${base}/sponsors`, { name: unique("Overlap sponsor") });
  const charge = await staff.post<{ payment_id: number }>(`${base}/sponsors/${sponsor.id}/charges`, {
    amount: "15.00", description: "Overlap sponsorship",
  });
  const { url } = await staff.post<{ url: string }>(`${base}/payments/${charge.payment_id}/pay-link`);
  return { payToken: lastSegment(url) };
}

export async function seedTechnicianLink(staff: StaffApi) {
  await staff.enableFeatures("inventory.repairs");
  const technician = await staff.post<{ id: number }>(`/admin/makerspaces/${staff.makerspaceId}/technicians`, {
    name: "Overlap technician", phone: E2E_PHONE, coverage: [{ kind: "inventory" }],
  });
  const { url } = await staff.post<{ url: string }>(`/admin/technicians/${technician.id}/opt-in-link`);
  return { technicianToken: lastSegment(url) };
}

async function createFixtureAccount(staff: StaffApi, label: string) {
  const username = unique(label).replaceAll(" ", "");
  const account = { username, email: `${username}@e2e.local`, password: "Overlap-Account-73!" };
  const base = `/admin/makerspaces/${staff.makerspaceId}`;
  const roles = rowsOf(await staff.get<{ slug: string; id: number }[] | { results: { slug: string; id: number }[] }>(`${base}/roles`));
  const community = roles.find(role => role.slug === "member");
  expect(community, "the built-in Member role").toBeDefined();
  await ensureRecentAuthentication(staff);
  const { id, user } = await staff.post<{ id: number; user: { id: number } }>(`${base}/memberships`, {
    ...account, role_ids: [community!.id],
  });
  return { account, userId: user.id, membershipId: id };
}

export async function seedHandover(staff: StaffApi): Promise<Account> {
  await staff.installModules("guest_handover");
  await staff.enableFeatures("loans.enabled");
  const { account, userId } = await createFixtureAccount(staff, "overlaphandover");
  const grant = await staff.post<{ kind: string }>(`/admin/makerspaces/${staff.makerspaceId}/staff-roles/`, {
    user_id: userId, roles: ["handover"],
  });
  expect(grant.kind).toBe("granted");
  return account;
}

export async function seedAssignedEvent(staff: StaffApi): Promise<Account> {
  await staff.installModules("events");
  const { account } = await createFixtureAccount(staff, "overlapassigned");
  const assignee = await memberApi(staff.request, account);
  const event = await publishedEvent(staff, unique("Overlap assigned event"));
  const { token } = await staff.post<{ token: string }>(`/admin/events/${event.id}/staff-invites/`, {
    permissions: ["check_in"], send_email: false,
  });
  const grant = await assignee.post<{ event: number }>("/admin/event-staff-invites/redeem/", { token });
  expect(grant.event).toBe(event.id);
  return account;
}

function lastSegment(url: string) {
  return decodeURIComponent(new URL(url, "http://localhost").pathname.split("/").filter(Boolean).at(-1)!);
}
