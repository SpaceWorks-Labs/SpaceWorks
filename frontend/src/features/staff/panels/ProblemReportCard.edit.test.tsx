import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { ProblemReportCard } from "./ProblemReportCard";
import type { Makerspace } from "./shared";

// UI-EDIT-A 1.0.0 (decision 1121): triaging a member's problem report, by report state.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
const row = { id: 3, requester_username: "ada", label: "Drill", note: "Chuck slips", created_at: "2026-11-01T10:00:00Z",
  items: [{ id: 8, product_name: "Drill", issued_quantity: 2, tracking_mode: "quantity" }] };
function mount(onTriaged = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <ProblemReportCard row={row} makerspace={{ id: 7 } as Makerspace} onTriaged={onTriaged} /></QueryClientProvider>);
  return onTriaged;
}
beforeEach(() => { request.mockReset(); });

describe("problem report triage by state", () => {
  it("an open report needs a quantity before a damage outcome can be saved, then saves it", async () => {
    request.mockResolvedValue({});
    const onTriaged = mount();
    fireEvent.click(screen.getByRole("radio", { name: "Damaged" }));
    expect(screen.getByRole("button", { name: "Save triage" })).toBeDisabled();
    fireEvent.change(screen.getByPlaceholderText("0"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save triage" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/7/problem-reports/3/triage", expect.objectContaining({
      method: "POST", body: JSON.stringify({ outcome: "damaged", resolutions: [{ item_id: 8, quantity: 1 }], note: "" }) })));
    await waitFor(() => expect(onTriaged).toHaveBeenCalled());
  });

  it("a report already triaged at another desk explains itself and refreshes the queue", async () => {
    request.mockRejectedValue(new StructuredApiError(409, { code: "invalid_transition", detail: "Problem report has already been triaged." }));
    const onTriaged = mount();
    fireEvent.click(screen.getByRole("button", { name: "Save triage" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already moved on/);
    expect(screen.queryByText("Problem report has already been triaged.")).not.toBeInTheDocument();
    await waitFor(() => expect(onTriaged).toHaveBeenCalled());
  });

  it("a refused quantity keeps the form and does not refresh", async () => {
    request.mockRejectedValue(new StructuredApiError(400, { code: "return_validation_error", detail: "Triage quantity exceeds issued quantity for this item." }));
    const onTriaged = mount();
    fireEvent.click(screen.getByRole("radio", { name: "Missing" }));
    fireEvent.change(screen.getByPlaceholderText("0"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save triage" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Triage quantity exceeds issued quantity for this item.");
    expect(screen.getByPlaceholderText("0")).toHaveValue(2);
    expect(onTriaged).not.toHaveBeenCalled();
  });
});
