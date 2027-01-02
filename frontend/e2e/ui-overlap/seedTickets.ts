import { expect } from "@playwright/test";
import { SEED } from "../helpers";
import { isoIn, publishedEvent, registerByApi, unique, type StaffApi } from "../r2";

export async function seedAttendee(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events", "membership");
  await staff.enableFeatures("events.attendance_confirmation");
  const event = await publishedEvent(staff, unique("Overlap attendee workshop"));
  const registration = await registerByApi(member, event) as { registration_id?: number };
  expect(registration.registration_id).toBeGreaterThan(0);
  await staff.post(`/admin/events/${event.id}/attendance-confirmation/`, { kind: "confirmation" });
  return { attendeeEventId: event.id, registrationId: registration.registration_id! };
}

export async function seedCrew(staff: StaffApi) {
  await staff.installModules("events");
  await staff.enableFeatures("events.crew");
  const event = await publishedEvent(staff, unique("Overlap crew workshop"));
  const { user } = await staff.membershipOf();
  await staff.patch(`/admin/events/${event.id}/participation-settings/`, { crew_signup_open: true });
  await staff.post(`/admin/events/${event.id}/crew/`, { member_id: user.id, crew_role: "Workshop crew" });
  return { crewEventId: event.id };
}

export async function seedEventOrder(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events");
  await staff.enableFeatures("events.ticket_types", "events.orders", "events.seat_holds", "charges.enabled", "charges.events");
  const event = await publishedEvent(staff, unique("Overlap ticket order"));
  const ticket = await staff.post<{ id: number }>(`/admin/events/${event.id}/ticket-types/`, {
    name: "Workshop ticket", amount: "0.00",
  });
  const { order } = await member.post<{ order: { id: number } }>(
    `/member/makerspaces/${staff.makerspaceId}/events/${event.id}/orders/`,
    { tickets: [{ ticket_type_id: ticket.id, quantity: 1 }] },
  );
  return { eventOrderId: order.id };
}

export async function seedSeriesPass(staff: StaffApi, member: StaffApi) {
  await staff.installModules("events");
  await staff.enableFeatures("events.ticket_types", "events.orders", "events.seat_holds",
    "events.series_passes", "charges.enabled", "charges.events");
  const { series } = await staff.post<{ series: { id: number } }>(`/admin/makerspaces/${staff.makerspaceId}/event-series/`, {
    title: unique("Overlap workshop series"), is_public: true, capacity: 20,
    recurrence_timezone: "UTC", dtstart_local_date: isoIn(120).slice(0, 10), dtstart_local_time: "10:00:00",
    recurrence_rule: "FREQ=WEEKLY;COUNT=3", duration_minutes: 90,
  });
  const base = `/admin/event-series/${series.id}`;
  await staff.post(`${base}/publish/`);
  const pass = await staff.post<{ id: number }>(`${base}/pass-types/`, {
    name: "Overlap season pass", amount: "15.00", capacity: 6, occurrence_refund_amount: "5.00",
  });
  const listed = await member.get<{ id: number }[]>(`/member/makerspaces/${staff.makerspaceId}/event-series/${series.id}/passes/`);
  expect(listed.map(row => row.id)).toContain(pass.id);
  return { seriesId: series.id };
}

export async function seedShopOrder(member: StaffApi, variantId: number) {
  const base = `/public/m/${SEED.slug}/shop`;
  const lines = [{ variant_id: variantId, quantity: 1 }];
  const { digest } = await member.post<{ digest: string }>(`${base}/quote/`, { lines });
  const { order } = await member.post<{ order: { id: number } }>(`${base}/orders/`, { lines, quote_digest: digest });
  return { shopOrderId: order.id };
}
