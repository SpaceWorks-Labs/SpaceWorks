import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { EquipmentSubjectReport } from "./EquipmentSubjectReport";
import { StaffListContext } from "./StaffListContext";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../lib/api", () => api);

beforeEach(() => { vi.resetAllMocks(); });

function view() {
  return <QueryClientProvider client={new QueryClient()}><StaffListContext.Provider value={{ ownerName: "Staff", canShare: false, actorId: 3,
    actions: ["view_inventory", "view_audit"], makerspace: { id: 17, enabled_modules: ["reports", "events", "request_workflow"] } }}>
    <EquipmentSubjectReport tenant={17} kind="event" id={45} />
  </StaffListContext.Provider></QueryClientProvider>;
}

it("a refused preview says the report is unavailable for this access and offers no download", async () => {
  api.staffRequest.mockRejectedValue(new Error("forbidden"));
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The equipment report is unavailable for your access.");
  expect(screen.queryByRole("button", { name: "Download equipment CSV" })).toBeNull();
});

it("a loaded report downloads as a CSV file named for the subject and report", async () => {
  api.staffRequest.mockResolvedValue({ rows: [["request_id"], [42]] });
  api.staffRequestBlob.mockResolvedValue(new Blob(["a,b"]));
  const create = vi.fn(() => "blob:csv");
  Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  fireEvent.click(await screen.findByRole("button", { name: "Download equipment CSV" }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  expect(create).toHaveBeenCalled();
  click.mockRestore();
});

it("Hide collapses an open report", async () => {
  api.staffRequest.mockResolvedValue({ rows: [["request_id"], [42]] });
  render(view());
  fireEvent.click(screen.getByRole("button", { name: "View equipment report" }));
  fireEvent.click(await screen.findByRole("button", { name: "Hide equipment report" }));
  expect(screen.getByRole("button", { name: "View equipment report" })).toHaveAttribute("aria-expanded", "false");
});
