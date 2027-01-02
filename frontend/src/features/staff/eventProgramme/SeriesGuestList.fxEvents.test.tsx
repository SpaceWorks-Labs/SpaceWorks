import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { formatEventDateTime } from "../../events/formatEventDateTime";
import { SeriesGuestList } from "./SeriesGuestList";

vi.mock("../../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../../lib/api")>(), staffRequest: vi.fn() }));

const OCCURRENCES = { count: 2, next: null, previous: null, results: [
  { id: 4123, starts_at: "2027-03-02T18:00:00Z", timezone_name: "Europe/Berlin" },
  { id: 4124, starts_at: "2027-03-09T18:00:00Z", timezone_name: "Europe/Berlin" },
] };
const GUESTS = { count: 1, next: null, previous: null, results: [{ member_id: 5, registration_id: null, name: "Ada",
  occurrences: [{ event_id: 4123, registration_id: 71, status: "pending_approval", attended_at: null }] }] };

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockImplementation(async (path: string) => (path.includes("/occurrences/") ? OCCURRENCES : GUESTS) as never);
});

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><SeriesGuestList seriesId={8} /></QueryClientProvider>);
}

// persona-fx-events F6: sessions read as dates in the event's zone and statuses as words, not ids and codes.
it("labels each session by its date and status label, never by occurrence id", async () => {
  mount();
  const first = formatEventDateTime("2027-03-02T18:00:00Z", "Europe/Berlin");
  expect(await screen.findByText(`${first} · Awaiting approval`)).toBeInTheDocument();
  expect(screen.queryByText(/Occurrence 4123/)).toBeNull();
  expect(screen.queryByText(/pending_approval/)).toBeNull();
  const statuses = within(screen.getByLabelText("Registration status")).getAllByRole("option").map(option => option.textContent);
  expect(statuses).toContain("Awaiting approval");
  expect(statuses).not.toContain("pending_approval");
});

it("filters by a session chosen from a date select instead of a typed id", async () => {
  mount();
  const second = formatEventDateTime("2027-03-09T18:00:00Z", "Europe/Berlin");
  const select = screen.getByLabelText("Session date");
  expect(await within(select).findByRole("option", { name: second })).toBeInTheDocument();
  expect(screen.queryByLabelText("Occurrence ID")).toBeNull();
  fireEvent.change(select, { target: { value: "4124" } });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/event-series/8/guests/?page=1&event_id=4124"));
  expect(staffRequest).toHaveBeenCalledWith("/admin/event-series/8/occurrences/?page=1&page_size=200");
});
