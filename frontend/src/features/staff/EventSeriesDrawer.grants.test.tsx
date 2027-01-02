import { formatEventDateTime } from "../events/formatEventDateTime";
import { formatDateTime } from "../../lib/format";
import { fireEvent, render as rtlRender, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
// Screens now read query-backed switches (help-centre bootstrap, #184 charge flags), so every render needs a client.
function render(ui: Parameters<typeof rtlRender>[0], options?: Parameters<typeof rtlRender>[1]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children?: Parameters<typeof rtlRender>[0] }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return rtlRender(ui, { wrapper, ...options });
}
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { query, occurrences, update, preview } = vi.hoisted(() => ({
  query: vi.fn(), occurrences: vi.fn(), update: vi.fn(), preview: vi.fn(),
}));
vi.mock("./eventSeriesApi", async (importOriginal) => ({ ...await importOriginal<typeof import("./eventSeriesApi")>(),
  useEventSeries: query, useEventSeriesOccurrences: occurrences,
  useUpdateEventSeries: () => ({ mutate: update, reset: vi.fn() }),
  usePreviewEventSeries: () => ({ mutate: preview, reset: vi.fn() }),
  useEventSeriesAction: () => ({ mutate: vi.fn() }) }));
vi.mock("../../components/ui", async (importOriginal) => ({ ...await importOriginal<typeof import("../../components/ui")>(), ConfirmDialog: () => null }));
vi.mock("./ImageUploader", () => ({ ImageUploader: () => <p>Series image editor</p> }));
vi.mock("./EventSeriesCollaborators", () => ({ EventSeriesCollaborators: () => <p>Series collaborators</p> }));
vi.mock("./EventStaffAccess", () => ({ EventStaffAccess: () => <p>Series staff management</p> }));
vi.mock("./EventTicketTemplates", () => ({ EventTicketTemplates: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
import { EventSeriesDrawer } from "./EventSeriesDrawer";

describe("series grant boundaries", () => {
  beforeEach(() => {
    update.mockReset();
    preview.mockReset().mockImplementation((_payload, options) => options.onSuccess({
      added_dates: [], cancelled_dates: [], live_registration_count: 0,
    }));
    occurrences.mockReturnValue({ data: { count: 1, results: [{ id: 31, starts_at: "2026-10-15T10:00:00Z", status: "published" }] } });
    query.mockReturnValue({ data: { id: 12, title: "Series", status: "draft", description: "", location: "",
      recurrence_rule: "FREQ=WEEKLY;INTERVAL=1", recurrence_timezone: "UTC", dtstart_local_date: "2026-10-15", dtstart_local_time: "10:00", duration_minutes: 60,
      capacity: 20, payment_amount: "10.00", is_public: false, custom_form: null, registration_requires_approval: false,
      registration_cutoff_lead_minutes: null, updated_at: "2026-10-14", future_occurrence_count: 0, series_override_fields: [],
      staff_permissions: [], can_manage_staff: false } });
  });
  // The series page is tabbed through the URL (seriesTab); the schedule and details editors live under Settings.
  const mount = (permissions: string[], tab = "settings") => {
    const onSelectOccurrence = vi.fn();
    query.mockReturnValue({ ...query(), data: { ...query().data, staff_permissions: permissions } });
    render(<MemoryRouter initialEntries={[`/?seriesTab=${tab}`]}><EventSeriesDrawer seriesId={12} makerspaceId={8} onClose={vi.fn()} onSelectOccurrence={onSelectOccurrence} /></MemoryRouter>);
    return onSelectOccurrence;
  };
  it("lets schedule grants edit recurrence without changing details or price", () => {
    mount(["publish_schedule"]);
    expect(screen.getByLabelText("First local date")).toBeEnabled();
    expect(screen.getByLabelText("Series title")).toBeDisabled();
    expect(screen.getByLabelText("Price per occurrence")).toBeDisabled();
    expect(screen.queryByText("Series staff management")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Duration (minutes)"), { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "Save future occurrences" }));
    expect(preview).toHaveBeenCalledWith({ duration_minutes: 90, effective_from: expect.any(String) }, expect.anything());
    expect(update).toHaveBeenCalledWith(preview.mock.calls[0][0], expect.anything());
  });
  it("lets detail grants edit descriptions without rescheduling", () => {
    mount(["edit_details"]);
    expect(screen.getByLabelText("Series title")).toBeEnabled();
    expect(screen.getByLabelText("First local date")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Publish series" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Price per occurrence")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "An updated description" } });
    fireEvent.click(screen.getByRole("button", { name: "Save future occurrences" }));
    expect(update).toHaveBeenCalledWith({ description: "An updated description" }, expect.anything());
    expect(preview).not.toHaveBeenCalled();
  });
  it("requires confirmation for the exact dates returned by preview", () => {
    const cancelledDates = ["2026-10-15T10:00:00Z", "2026-10-22T10:00:00Z"];
    preview.mockImplementation((_payload, options) => options.onSuccess({
      added_dates: ["2026-10-15T11:00:00Z"], cancelled_dates: cancelledDates, live_registration_count: 1,
    }));
    query.mockReturnValue({ data: { ...query().data, status: "published", recurrence_rule: "FREQ=WEEKLY;COUNT=2" } });
    mount(["publish_schedule"]);
    fireEvent.change(screen.getByLabelText("Every"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save future occurrences" }));
    expect(update).not.toHaveBeenCalled();
    const dialog = within(screen.getByRole("dialog", { name: "Confirm schedule change" }));
    expect(dialog.getByText(/2 occurrences will be cancelled.*1 active registration is affected/)).toBeVisible();
    expect(dialog.getAllByRole("listitem").map(item => item.textContent)).toEqual(cancelledDates.map(date =>
      formatEventDateTime(date, "UTC"))); // names its zone (screens-01a-r4)
    fireEvent.click(dialog.getByRole("button", { name: "Save schedule change" }));
    expect(update).toHaveBeenCalledWith({
      recurrence_rule: "FREQ=WEEKLY;COUNT=2;INTERVAL=2", effective_from: expect.any(String),
    }, expect.anything());
    expect(update.mock.calls[0][0]).toEqual(preview.mock.calls[0][0]);
  });
  it("displays an occurrence's own day when its zone differs from the series", () => {
    const starts = "2026-10-15T01:30:00Z";
    occurrences.mockReturnValue({ data: { count: 1, results: [{ id: 32, starts_at: starts,
      status: "published", timezone_name: "America/Los_Angeles" }] } });
    mount(["check_in"], "occurrences");
    const label = new Intl.DateTimeFormat(navigator.language, { dateStyle: "long", timeZone: "America/Los_Angeles" }).format(new Date(starts));
    expect(screen.getByLabelText(label)).toHaveTextContent("14");
    expect(screen.getByRole("button", { name: name => name.includes(formatDateTime(starts, {
      dateStyle: "medium", timeStyle: "short", timeZone: "America/Los_Angeles",
    })) })).toBeVisible();
  });
  it("keeps attendance grants on occurrence navigation", () => {
    const onSelectOccurrence = mount(["check_in"], "occurrences");
    expect(screen.queryByRole("button", { name: "Save future occurrences" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Occurrences" })).toBeInTheDocument();
    expect(screen.queryByText("Series collaborators")).not.toBeInTheDocument();
    expect(screen.queryByText("Series staff management")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Settings" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: (name) => name.includes(formatDateTime("2026-10-15T10:00:00Z", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" })) }));
    expect(onSelectOccurrence).toHaveBeenCalledWith(31);
    expect(update).not.toHaveBeenCalled();
  });
});
