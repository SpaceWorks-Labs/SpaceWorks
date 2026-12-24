import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { BookingStaffAccess } from "./BookingStaffAccess";
import { EventHelperInvites } from "./EventHelperInvites";
import { EventStaffAccess } from "./EventStaffAccess";
import { renderStaffPanel } from "./staffPanelTestkit";

const grant = { id: 8, user: 12, user_name: "Asha Rao", permissions: ["check_in"], granted_by: 1, created_at: "2026-10-01T00:00:00Z", revoked_at: null, revoked_by: null };
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([path]) => path);

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("staff-grants/?")
    ? { count: 30, next: "x", previous: null, results: [grant] } : { count: 0, next: null, previous: null, results: [] }));
});

it.each([
  ["event staff access", <EventStaffAccess makerspaceId={2} target={{ kind: "event", id: 5 }} />, "/admin/event-staff-grants/8/revoke/"],
  ["helper invitations", <EventHelperInvites makerspaceId={2} eventId={5} held={["check_in"]} />, "/admin/event-staff-grants/8/revoke/"],
  ["booking staff access", <BookingStaffAccess makerspaceId={2} target={{ id: 5 }} />, "/admin/booking-staff-grants/8/revoke/"],
])("screens-01a F7: %s names the person and asks before revoking", async (_name, panel, path) => {
  renderStaffPanel(panel);
  fireEvent.click(await screen.findByRole("button", { name: "Revoke Asha Rao (account #12)" }));
  const dialog = await screen.findByRole("dialog", { name: "Revoke Asha Rao (account #12)?" });
  expect(posts()).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));
  await waitFor(() => expect(posts()).toEqual([path]));
});

it("screens-01a F6: a co-organizer reaches helpers past the first page", async () => {
  renderStaffPanel(<EventHelperInvites makerspaceId={2} eventId={5} held={["check_in"]} />);
  await screen.findByRole("button", { name: /Revoke Asha Rao/ });
  fireEvent.click(screen.getByRole("button", { name: /Next/ }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/events/5/staff-grants/?page=2"));
});
