import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";

// UI-EDIT-A 1.0.0 (decision 1121): a booking decided at another desk while the reject dialog was open. The refusal
// shows inside the dialog with the typed reason kept, and the queue refreshes to show the booking's real state.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest }));
vi.mock("./useDomainSettingsDialog", () => ({ useDomainSettingsDialog: () => ({ actions: [], dialog: null }) }));
vi.mock("./ListViewControls", () => ({ ListViewControls: () => null }));
vi.mock("./quickCreate", () => ({ useQuickCreate: () => undefined }));

import { BookingsPanel } from "./BookingsPanel";

const pending = { id: 41, space_id: 4, space_name: "Laser bench", name: "Ada", email: "ada@example.test", phone: "1",
  starts_at: "2026-11-01T10:00:00Z", ends_at: "2026-11-01T11:00:00Z", status: "pending", custom_answers: null, payment: null };
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
let queueReads = 0;

beforeEach(() => {
  queueReads = 0;
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.startsWith("/admin/makerspaces/7/bookings/")) { queueReads += 1; return page(path.includes("status=pending") ? [pending] : []); }
    if (path.startsWith("/admin/makerspaces/7/booking-issues/")) return { ...page([]), open_count: 0 };
    if (path.startsWith("/admin/makerspaces/7/spaces/")) return page([]);
    if (path === "/admin/bookings/41/reject/") throw new StructuredApiError(409, { code: "invalid_transition", detail: "Only pending bookings can be rejected." });
    throw new Error("unexpected " + path);
  });
});

it("keeps the reject dialog and its reason open on a refusal, shows it once inside, and refreshes the queue", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MemoryRouter initialEntries={["/admin/bookings"]}><BookingsPanel makerspaceId={7} /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "More actions for Ada" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Reject with reason" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText(/Reason \(required\)/), { target: { value: "Closed that day" } });
  const before = queueReads;
  fireEvent.click(within(dialog).getByRole("button", { name: "Reject booking request" }));
  expect(await within(dialog).findByText("Only pending bookings can be rejected.")).toBeInTheDocument();
  expect(screen.getAllByText("Only pending bookings can be rejected.")).toHaveLength(1);
  expect(within(dialog).getByLabelText(/Reason \(required\)/)).toHaveValue("Closed that day");
  await waitFor(() => expect(queueReads).toBeGreaterThan(before));
});
