import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { EquipmentSubjectReport } from "./EquipmentSubjectReport";
import { StaffListContext } from "./StaffListContext";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), ...api }));

beforeEach(() => { vi.resetAllMocks(); });

function view() {
  return <QueryClientProvider client={new QueryClient()}><StaffListContext.Provider value={{ ownerName: "Staff", canShare: false, actorId: 3,
    actions: ["view_inventory", "view_audit"], makerspace: { id: 17, enabled_modules: ["reports", "events", "request_workflow"] } }}>
    <EquipmentSubjectReport tenant={17} kind="event" id={45} />
  </StaffListContext.Provider></QueryClientProvider>;
}

it("a refused preview says the report is unavailable for this access and offers no download", async () => {
  api.staffRequest.mockRejectedValue(Object.assign(new Error("forbidden"), { status: 403 }));
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The equipment report is unavailable for your access.");
  expect(screen.queryByRole("button", { name: "Download equipment CSV" })).toBeNull();
});

it("a loaded report estimates and prepares a CSV for the same subject", async () => {
  api.staffRequest.mockImplementation(async path => {
    if (path.includes("/estimate?")) return { row_count: 1, at_least: false, background_available: true };
    if (path.includes("/jobs?")) return { results: [] };
    return { rows: [["request_id"], [42]] };
  });
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  fireEvent.click(await screen.findByRole("button", { name: "Download equipment CSV" }));
  expect(await screen.findByRole("button", { name: "Prepare CSV in background" })).toBeEnabled();
  await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith(
    "/admin/makerspace/17/reports/event-equipment/export/estimate?subject_kind=event&subject_id=45&format=csv"));
});

it("Hide collapses an open report", async () => {
  api.staffRequest.mockResolvedValue({ rows: [["request_id"], [42]] });
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  fireEvent.click(await screen.findByRole("button", { name: "Hide equipment report" }));
  expect(screen.getByRole("button", { name: "View equipment report" })).toHaveAttribute("aria-expanded", "false");
});
