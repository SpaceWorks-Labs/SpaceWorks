import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
vi.mock("./EventOverview", () => ({ EventOverview: () => null, EventAtAGlance: () => null }));
vi.mock("./EventDrawerMore", () => ({ EventDrawerMore: () => null }));
vi.mock("./eventProgramme", () => ({ EventReadinessPanel: () => null, EventDayPanel: () => null }));
vi.mock("./eventProgramme/EventCoverUploader", () => ({ EventCoverUploader: () => null }));
vi.mock("./EventEquipmentDesk", () => ({ EventEquipmentDesk: () => null }));
vi.mock("./EquipmentSubjectReport", () => ({ EquipmentSubjectReport: () => null }));
vi.mock("./RelatedFactsPanel", () => ({ RelatedFactsPanel: () => null }));
vi.mock("./eventLinks/EventCrossLinks", () => ({ EventCrossLinks: () => null }));
vi.mock("./EventVenueBookingPanel", () => ({ EventVenueBookingPanel: () => null }));

import { EventDrawer } from "./EventDrawer";
import { EventSeriesDrawer } from "./EventSeriesDrawer";
import { eventSeriesKeys } from "./eventSeriesApi";
import { eventKeys } from "./eventsApi";
import { StructuredApiError } from "../../lib/api";
import { renderStaffPanel } from "./staffPanelTestkit";

const permissions = ["edit_details", "publish_schedule"];
const event = {
  id: 4, title: "Robotics", description: "Old text", location: "Hall", status: "published", capacity: 20, payment_amount: "0.00",
  updated_at: "1", starts_at: "2030-10-20T10:00:00Z", ends_at: "2030-10-20T12:00:00Z", timezone_name: "UTC",
  registration_requires_approval: false, registration_cutoff_at: null, registration_cutoff_lead_minutes: null,
  cancellation_cutoff_hours: null, custom_form: null, is_public: false, series_override_fields: [],
  staff_permissions: permissions, can_manage_staff: false, registration_counts: {},
};
const series = {
  id: 12, title: "Weekly class", status: "published", description: "Old text", location: "", recurrence_rule: "FREQ=WEEKLY;INTERVAL=1",
  recurrence_timezone: "UTC", dtstart_local_date: "2030-10-15", dtstart_local_time: "10:00", duration_minutes: 60, capacity: 20,
  payment_amount: "10.00", is_public: false, custom_form: null, registration_requires_approval: false,
  registration_cutoff_lead_minutes: null, updated_at: "1", future_occurrence_count: 6, last_generation_error_code: "MemoryError",
  staff_permissions: permissions, can_manage_staff: false,
};

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method) return Promise.reject(new StructuredApiError(500, { detail: "The server failed." }));
    if (path === "/admin/events/4/") return Promise.resolve(event);
    if (path === "/admin/event-series/12/") return Promise.resolve(series);
    return Promise.resolve({ count: 0, next: null, previous: null, results: [] });
  });
});

async function open(action: string) {
  const direct = screen.queryByRole("button", { name: action });
  if (direct) { fireEvent.click(direct); return; }
  fireEvent.click(await screen.findByRole("button", { name: /More actions/ }));
  fireEvent.click(await screen.findByRole("menuitem", { name: action }));
}

it("screens-01a F13: a refused event cancellation stays in its dialog", async () => {
  renderStaffPanel(<EventDrawer eventId={4} makerspaceId={2} onClose={vi.fn()} />);
  await screen.findByRole("heading", { name: "Robotics" });
  await open("Cancel event…");
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel event" }));
  expect(await within(screen.getByRole("dialog")).findByRole("alert")).toHaveTextContent("The server failed.");
});

it("screens-01a F13, F20: cancelling a series says what happens, and a refusal stays in its dialog", async () => {
  renderStaffPanel(<EventSeriesDrawer seriesId={12} makerspaceId={2} onClose={vi.fn()} onSelectOccurrence={vi.fn()} />);
  await screen.findByRole("heading", { name: "Weekly class" });
  expect(screen.queryByText(/MemoryError/)).toBeNull();
  await open("Cancel series…");
  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.getByText(/6 upcoming occurrences will be cancelled\..*notified.*refund.*cannot be undone/)).toBeInTheDocument();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel series" }));
  expect(await within(screen.getByRole("dialog")).findByRole("alert")).toHaveTextContent("The server failed.");
});

it("screens-01a F4: a series photo upload keeps the typed description", async () => {
  const { client } = renderStaffPanel(<EventSeriesDrawer seriesId={12} makerspaceId={2} onClose={vi.fn()} onSelectOccurrence={vi.fn()} />, "/?seriesTab=settings");
  fireEvent.change(await screen.findByDisplayValue("Old text"), { target: { value: "New text" } });
  act(() => { client.setQueryData(eventSeriesKeys.detail(12), { ...series, image_url: "/x.webp", location: "Annex", updated_at: "2" }); });
  await waitFor(() => expect(screen.getByDisplayValue("Annex")).toBeInTheDocument());
  expect(screen.getByDisplayValue("New text")).toBeInTheDocument();
});

it("screens-01a F4: an event cover upload keeps the typed essentials", async () => {
  const { client } = renderStaffPanel(<EventDrawer eventId={4} makerspaceId={2} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit essentials" }));
  fireEvent.change(screen.getByDisplayValue("Robotics"), { target: { value: "Robotics night" } });
  act(() => { client.setQueryData(eventKeys.detail(4), { ...event, image_url: "/x.webp", location: "Annex", updated_at: "2" }); });
  await waitFor(() => expect(screen.getByDisplayValue("Annex")).toBeInTheDocument());
  expect(screen.getByDisplayValue("Robotics night")).toBeInTheDocument();
});
