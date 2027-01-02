import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";

const { query, occurrences, previewState } = vi.hoisted(() => ({
  query: vi.fn(), occurrences: vi.fn(), previewState: { error: null as unknown },
}));
vi.mock("./eventSeriesApi", async (importOriginal) => ({ ...await importOriginal<typeof import("./eventSeriesApi")>(),
  useEventSeries: query, useEventSeriesOccurrences: occurrences,
  useUpdateEventSeries: () => ({ mutate: vi.fn(), reset: vi.fn(), error: null, isPending: false }),
  usePreviewEventSeries: () => ({ mutate: vi.fn(), reset: vi.fn(), error: previewState.error, isPending: false }),
  useEventSeriesAction: () => ({ mutate: vi.fn(), error: null }) }));
vi.mock("../../components/ui", async (importOriginal) => ({ ...await importOriginal<typeof import("../../components/ui")>(), ConfirmDialog: () => null }));
vi.mock("./ImageUploader", () => ({ ImageUploader: () => null }));
vi.mock("./EventSeriesCollaborators", () => ({ EventSeriesCollaborators: () => null }));
vi.mock("./EventStaffAccess", () => ({ EventStaffAccess: () => null }));
vi.mock("./EventTicketTemplates", () => ({ EventTicketTemplates: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
import { EventSeriesDrawer } from "./EventSeriesDrawer";

const RULE_ERROR = "The rule does not produce an occurrence.";

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/?seriesTab=settings"]}>
    <EventSeriesDrawer seriesId={12} makerspaceId={8} onClose={vi.fn()} onSelectOccurrence={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
}

beforeEach(() => {
  occurrences.mockReturnValue({ data: { count: 0, results: [] } });
  query.mockReturnValue({ data: { id: 12, title: "Series", status: "draft", description: "", location: "",
    recurrence_rule: "FREQ=WEEKLY;INTERVAL=1", recurrence_timezone: "UTC", dtstart_local_date: "2026-10-15",
    dtstart_local_time: "10:00", duration_minutes: 60, capacity: 20, payment_amount: "10.00", is_public: false,
    custom_form: null, registration_requires_approval: false, registration_cutoff_lead_minutes: null,
    updated_at: "2026-10-14", future_occurrence_count: 0, series_override_fields: [],
    staff_permissions: ["publish_schedule"], can_manage_staff: false } });
});

// persona-fx-events-r2 F10: a schedule refusal is announced once, on its own control, not again in the alert.
it("shows a recurrence refusal once, on the Repeats control, with no general alert", () => {
  previewState.error = new StructuredApiError(400, { recurrence_rule: [RULE_ERROR] });
  mount();
  expect(screen.getAllByText(RULE_ERROR)).toHaveLength(1);
  expect(screen.getByLabelText("Repeats")).toHaveAttribute("aria-invalid", "true");
  expect(screen.queryAllByRole("alert").filter(node => node.textContent?.includes(RULE_ERROR))).toHaveLength(0);
});

it("still announces a refusal that has no control of its own", () => {
  previewState.error = new StructuredApiError(400, { title: ["A title is required."] });
  mount();
  expect(screen.getAllByRole("alert").some(node => node.textContent === "A title is required.")).toBe(true);
});
