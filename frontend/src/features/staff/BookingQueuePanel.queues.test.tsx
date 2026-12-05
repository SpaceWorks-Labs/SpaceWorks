import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { BookingQueuePanel } from "./BookingQueuePanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest }));

const past = { id: 51, space_id: 4, space_name: "Hall", name: "Ada", email: "", phone: "", status: "confirmed", custom_answers: null,
  payment: null, starts_at: "2020-01-01T10:00:00Z", ends_at: "2020-01-01T12:00:00Z", created_at: "2019-12-01T10:00:00Z", note: "", public_token: "x" };
const counts = { pending: 3, confirmed: 5, rejected: 0, cancelled: 1, completed: 2, no_show: 0 };

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/bookings/")) return { count: 1, next: null, previous: null, results: [past], status_counts: counts };
    if (path.includes("/spaces/")) return { count: 0, next: null, previous: null, results: [] };
    return {};
  });
});

function renderPanel(status: "pending" | "confirmed" = "confirmed", onStatus = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BookingQueuePanel makerspaceId={7} status={status} onStatus={onStatus} onOpenBooking={vi.fn()} /></QueryClientProvider>);
  return onStatus;
}

it("opens confirmed bookings on Upcoming, soonest first, and shows a count on every status tab", async () => {
  renderPanel();
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringMatching(/status=confirmed&page=1&ordering=starts_at&window=upcoming$/)));
  expect(await screen.findByRole("tab", { name: "Awaiting review 3" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "All 11" })).toBeInTheDocument();
});

it("switches to past bookings newest first, and to another status from its tab", async () => {
  const onStatus = renderPanel();
  fireEvent.click(await screen.findByRole("radio", { name: "Past" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringMatching(/ordering=-starts_at&window=past$/)));
  fireEvent.click(screen.getByRole("tab", { name: "Cancelled 1" }));
  expect(onStatus).toHaveBeenCalledWith("cancelled");
});

it("searches by booking number or member, debounced", async () => {
  renderPanel("pending");
  fireEvent.change(await screen.findByLabelText("Booking number or member"), { target: { value: "#51" } });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringMatching(/q=%2351$/)));
});

it("offers complete and no-show on a confirmed booking that is over, behind a confirmation", async () => {
  renderPanel();
  fireEvent.click(await screen.findByRole("button", { name: "More actions for Ada" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Mark no-show" }));
  expect(screen.getByRole("dialog")).toHaveTextContent("Mark Ada as a no-show?");
  expect(staffRequest).not.toHaveBeenCalledWith("/admin/bookings/51/no-show/", expect.anything());
});
