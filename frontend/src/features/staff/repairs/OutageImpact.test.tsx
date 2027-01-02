import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { OutageImpact, ServiceStateDialog } from "./ServiceStateDialog";
import type { IssueDetail } from "./repairsApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function show(back = "") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <OutageImpact makerspaceId={4} roomId={6} back={back} />
  </QueryClientProvider>);
}

beforeEach(() => { api.staffRequest.mockReset(); });

it("previews the bookings and visible events an outage would meet before saving", async () => {
  api.staffRequest.mockResolvedValue({ already_out_of_service: false, booking_count: 2,
    bookings: [{ id: 8, starts_at: "2026-11-20T10:00:00Z", ends_at: "2026-11-20T12:00:00Z", status: "confirmed" }],
    events: [{ event_id: 3, title: "Robot night", event_status: "published" }], other_event_bookings: 1 });
  show("2026-11-21T09:00");
  expect(await screen.findByText("2 pending or confirmed bookings fall in this time.")).toBeVisible();
  expect(screen.getByText("Robot night")).toBeVisible();
  expect(screen.getByText("1 more booking holds the room for an event you cannot see.")).toBeVisible();
  const [path] = api.staffRequest.mock.calls[0];
  expect(path).toContain("/admin/makerspaces/4/room-outages/impact?room_id=6&expected_back_at=");
});

it("says so when nothing is booked and says the check failed, with a retry, when it did (screens-04 F13)", async () => {
  api.staffRequest.mockResolvedValueOnce({ already_out_of_service: false, booking_count: 0, bookings: [], events: [], other_event_bookings: 0 });
  const { unmount } = show();
  expect(await screen.findByText("No bookings fall in this time.")).toBeVisible();
  expect(api.staffRequest.mock.calls[0][0]).toBe("/admin/makerspaces/4/room-outages/impact?room_id=6");
  unmount();
  api.staffRequest.mockRejectedValueOnce(new Error("Server error"));
  show();
  expect(await screen.findByText(/We could not check bookings/)).toBeVisible();
  api.staffRequest.mockResolvedValueOnce({ already_out_of_service: false, booking_count: 1, bookings: [], events: [], other_event_bookings: 0 });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("1 pending or confirmed booking falls in this time.")).toBeVisible();
});

it.each([
  ["Block new bookings", "out_of_service:block", "Room 1 is out of service."],
  ["Only warn", "out_of_service:warn", "Room 1 is out of service. New bookings are still possible and show a warning."],
  ["", "in_service", "Room 1 is back in service."],
])("says the result in words, never as a code: %s (screens-04-r2 F6)", async (mode, state, text) => {
  api.staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { state, outage_id: 1, affected_bookings: mode ? [{ id: 8, starts_at: "2026-11-20T10:00:00Z", ends_at: "2026-11-20T12:00:00Z", status: "no_show" }] : [] }
    : { already_out_of_service: false, booking_count: 0, bookings: [], events: [], other_event_bookings: 0 });
  render(<QueryClientProvider client={new QueryClient()}><ServiceStateDialog makerspaceId={4} onClose={() => {}}
    issue={{ id: 1, title: "Leak", subject_type: "bookable_space", subject_id: 6, subject_label: "Room 1" } as IssueDetail} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("radio", { name: mode || "Back in service" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(text)).toBeVisible();
  if (mode) expect(screen.getByText(/\(No-show\)/)).toBeVisible();
});
