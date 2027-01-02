import { expect, type APIRequestContext, type Page } from "@playwright/test";
import { linkFromConsoleMessage, watchConsoleMail } from "../consoleMail";
import { API_URL, SEED } from "../helpers";
import { BASE_URL, MANAGER, MEMBER, memberApi, publishedEvent, unique, type StaffApi } from "../r2";

async function post<T>(request: APIRequestContext, path: string, data: unknown, status: number): Promise<T> {
  const result = await request.post(`${API_URL}/api/v1${path}`, { data });
  expect(result.status(), `POST ${path}`).toBe(status);
  return (status === 204 ? undefined : await result.json()) as T;
}

function tokenFrom(path: string) {
  return decodeURIComponent(path.split("/").at(-1)!);
}

const guestAddress = (kind: string) => `overlap-${kind}-${crypto.randomUUID()}@e2e.local`;

export async function seedGuestOrder(request: APIRequestContext, staff: StaffApi, variantId: number) {
  await staff.enableFeatures("shop.guest_checkout");
  const base = `/public/m/${SEED.slug}/shop`;
  const lines = [{ variant_id: variantId, quantity: 1 }];
  const { digest } = await post<{ digest: string }>(request, `${base}/quote/`, { lines }, 200);
  const email = guestAddress("shop");
  const mail = watchConsoleMail(email, "Verify your email");
  await post(request, `${base}/email-code/`, { email }, 204);
  const order = await post<{ status_token: string }>(request, `${base}/orders/`, {
    lines, quote_digest: digest, guest_name: "Overlap guest", guest_email: email, email_code: await mail.code(),
  }, 201);
  expect(Boolean(order.status_token)).toBe(true);
  return { guestShopToken: order.status_token };
}

export async function seedGuestDonation(request: APIRequestContext, staff: StaffApi, pledge: boolean) {
  await staff.enableFeatures("finance.donations", "finance.recurring_donations", "charges.enabled", "charges.donations");
  const base = `/public/${SEED.slug}/donations`;
  const donor_email = guestAddress(pledge ? "pledge" : "gift");
  const mail = watchConsoleMail(donor_email, "Verify your email");
  await post(request, `${base}/email-code`, { donor_email }, 202);
  const { status_token, manage_token } = await post<{ status_token?: string; manage_token?: string }>(
    request, `${base}/${pledge ? "pledges" : "give"}`, {
      donor_name: "Overlap donor", donor_email, email_code: await mail.code(), amount: "25.00",
      ...(pledge ? { interval: "monthly" } : {}),
    }, 201);
  const token = pledge ? manage_token : status_token;
  expect(Boolean(token)).toBe(true);
  return { donationToken: token! };
}

export async function seedTicketLinks(request: APIRequestContext, staff: StaffApi) {
  await staff.installModules("events", "membership");
  await staff.enableFeatures("events.ticket_types", "events.orders", "events.seat_holds", "events.transfers",
    "charges.enabled", "charges.events");
  const event = await publishedEvent(staff, unique("Overlap mailed tickets"), { registration_audience: "accounts" });
  const admin = `/admin/events/${event.id}`;
  const settings = await staff.get<Record<string, unknown>>(`${admin}/sales-settings/`);
  await staff.put(`${admin}/sales-settings/`, { ...settings, transfers_allowed: true });
  const ticket = await staff.post<{ id: number }>(`${admin}/ticket-types/`, { name: "Workshop ticket", amount: "0.00" });
  const buyer = await memberApi(request, MANAGER);
  const base = `/member/makerspaces/${staff.makerspaceId}`;
  const claim = watchConsoleMail(MEMBER.email, `Your ticket to ${event.title}`);
  const transfer = watchConsoleMail(MEMBER.email, `A ticket to ${event.title} for you`);
  const { order } = await buyer.post<{ order: { seats: { registration_id: number | null }[] } }>(
    `${base}/events/${event.id}/orders/`, {
      tickets: [{ ticket_type_id: ticket.id, quantity: 2 }], attendees: [MEMBER.email],
    });
  const registrationId = order.seats.find(seat => seat.registration_id)?.registration_id;
  expect(registrationId).toBeGreaterThan(0);
  await buyer.post(`${base}/event-registrations/${registrationId}/transfer/`, { email: MEMBER.email });
  return {
    ticketClaimToken: tokenFrom(await claim.link("/member/ticket-claims/")),
    ticketTransferToken: tokenFrom(await transfer.link("/member/ticket-transfers/")),
  };
}

async function broadcastUnsubscribe(staff: StaffApi) {
  await staff.installModules("membership", "notifications", "email");
  await staff.enableFeatures("membership.broadcasts", "notifications.member_preferences");
  await staff.patch(`/admin/makerspace/${staff.makerspaceId}/notification-rules`, {
    preferences: [{ feature: "members", channel: "email", enabled: true }],
  });
  const title = unique("Overlap workshop notice");
  const mail = watchConsoleMail(MEMBER.email, title);
  const { recipients } = await staff.post<{ recipients: number }>(`/notifications/broadcasts/${staff.makerspaceId}`, {
    title, body: "The overlap workshop is ready.",
  });
  expect(recipients).toBeGreaterThan(0);
  return mail.link("/unsubscribe/");
}

export async function seedUnsubscribe(staff: StaffApi) {
  const captured = SEED.overlap?.unsubscribe;
  if (captured) await staff.enableFeatures("notifications.member_preferences");
  const path = captured ? linkFromConsoleMessage(captured.mail, "/unsubscribe/") : await broadcastUnsubscribe(staff);
  const unsubscribeToken = tokenFrom(path);
  const landing = await staff.request.get(`${API_URL}/api/v1/notifications/unsubscribe/${encodeURIComponent(unsubscribeToken)}`, {
    maxRedirects: 0,
  });
  expect(landing.status(), "the mailed unsubscribe link contains a valid signed token").toBe(captured?.landing_status ?? 302);
  return { unsubscribeToken };
}

export async function seedHostingInvitation(staff: StaffApi) {
  const { invite_url } = await staff.post<{ invite_url: string }>(
    `/admin/makerspaces/${staff.makerspaceId}/hosting-invitations`, {
      invitee_email: guestAddress("hosting-invite"), space_name: "Overlap invited workshop",
    });
  const invitation = new URL(invite_url);
  const token = new URLSearchParams(invitation.hash.slice(1)).get("token");
  expect(Boolean(token)).toBe(true);
  return { hostingInviteToken: token! };
}

export async function seedHostingRequest(request: APIRequestContext) {
  const applicant_email = guestAddress("hosting-request");
  const mail = watchConsoleMail(applicant_email, "Confirm your Space Works hosting request");
  await post(request, "/public/hosting/requests", {
    applicant_name: "Overlap applicant", applicant_email, space_name: "Overlap hosted workshop",
    location: "Overlap Test Bench", description: "A disposable makerspace hosting request for the overlap sweep.",
  }, 202);
  const { hash } = new URL(await mail.link("/hosting/request"), BASE_URL);
  const token = new URLSearchParams(hash.slice(1)).get("token");
  expect(Boolean(token)).toBe(true);
  return { hostingRequestToken: token! };
}

export async function startAuthenticatorEnrollment(page: Page, attempt: number): Promise<string> {
  const enrollment = SEED.overlap?.enrollment;
  expect(enrollment, "Run seed_e2e --overlap to create the disposable passwordless browser session").toBeDefined();
  const origin = new URL(BASE_URL).origin;
  await page.context().addCookies([{ name: "refresh_token", value: enrollment!.refresh[attempt],
    domain: new URL(BASE_URL).hostname, path: "/api/v1/auth/", httpOnly: true, sameSite: "Lax" }]);
  const url = `${origin}/api/v1/auth`;
  const refreshed = await page.request.post(`${url}/refresh`, {
    data: { context: "person" }, headers: { Origin: origin, "X-Refresh-CSRF": "1" },
  });
  expect(refreshed.status(), "passwordless fixture session refresh").toBe(200);
  const { access } = await refreshed.json() as { access: string };
  const mail = watchConsoleMail(enrollment!.email, "Confirm authenticator enrollment");
  const start = await page.request.post(`${url}/reauth/enrollment/email`, {
    headers: { Origin: origin, Authorization: `Bearer ${access}` }, data: {},
  });
  expect(start.status(), "request the session-bound authenticator link").toBe(200);
  return mail.link("/reauth/confirm");
}
