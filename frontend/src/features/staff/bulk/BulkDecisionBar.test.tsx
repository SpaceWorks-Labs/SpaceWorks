import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { BulkDecisionBar } from "./BulkDecisionBar";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest }));

const rows = Array.from({ length: 55 }, (_, index) => ({ id: index + 1, label: `Request ${index + 1}` }));
const decisions = [{ key: "accept", label: "Accept" }, { key: "reject", label: "Reject", needsReason: true, danger: true }];
const mount = (onDone = vi.fn(), list = rows) => render(<QueryClientProvider client={new QueryClient()}>
  <BulkDecisionBar title="Decide several" rows={list} decisions={decisions} path={decision => `/admin/bulk/requests/${decision}`} onDone={onDone} />
</QueryClientProvider>);

beforeEach(() => { staffRequest.mockReset(); });

describe("decision 242 / U5: bulk decisions", () => {
  it("selects at most 50 and posts the ids with the reason", async () => {
    const done = vi.fn();
    staffRequest.mockResolvedValue({ decided: 50, ids: [] });
    mount(done);
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select the first 50" }));
    expect(screen.getByRole("checkbox", { name: "Request 51" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject… (50)" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Out of season" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject… (50)" }));
    // UX-PRO R2: a danger decision asks first, naming the count; nothing is sent before the confirm.
    const dialog = screen.getByRole("dialog", { name: "Reject 50 selected?" });
    expect(dialog).toHaveAccessibleDescription(/All 50 selected are decided together/);
    expect(staffRequest).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject (50)" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    const [path, init] = staffRequest.mock.calls[0];
    expect(path).toBe("/admin/bulk/requests/reject");
    expect(JSON.parse(init.body)).toEqual({ ids: rows.slice(0, 50).map(row => row.id), reason: "Out of season" });
  });

  it("cancelling the danger confirm sends nothing; a safe decision needs no confirm", async () => {
    staffRequest.mockResolvedValue({ decided: 2, ids: [1, 2] });
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 1" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 2" }));
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "No" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject… (2)" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Reject 2 selected?" })).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Reject 2 selected?" })).toBeNull());
    expect(staffRequest).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Accept (2)" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(1));
  });

  it("names the row that stopped an all-or-nothing batch on a 409", async () => {
    staffRequest.mockImplementation(() => Promise.reject(new StructuredApiError(409, { detail: "Nothing was changed", code: "bulk_failed", failed_id: 2,
      cause: { detail: "Request is no longer pending." } })));
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 1" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Accept (2)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was changed. Request 2 could not be decided: Request is no longer pending.");
  });

  it("sends the versions that were on screen and loads the list again after a refusal (api-contract-r3 F1)", async () => {
    const refused = vi.fn();
    staffRequest.mockImplementation(() => Promise.reject(new StructuredApiError(409, { detail: "Nothing was changed", code: "bulk_failed", failed_id: 2,
      cause: { code: "stale_version", detail: "This registration changed after you opened the list." } })));
    render(<QueryClientProvider client={new QueryClient()}><BulkDecisionBar title="Decide several" rows={[{ id: 1, label: "One", version: 3 }, { id: 2, label: "Two", version: 5 }]}
      decisions={[{ key: "approve", label: "Approve", sendVersions: true }]} path={decision => `/admin/bulk/event-registrations/${decision}`} onDone={vi.fn()} onRefused={refused} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Select all/ }));
    fireEvent.click(screen.getByRole("button", { name: "Approve (2)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Two could not be decided: This registration changed after you opened the list.");
    expect(JSON.parse(staffRequest.mock.calls[0][1].body)).toEqual({ ids: [1, 2], reason: "", versions: { 1: 3, 2: 5 } });
    expect(refused).toHaveBeenCalledTimes(1);
  });

  it("sends the version that was ticked, not the one a later load brought (api-contract-r5 F3)", async () => {
    staffRequest.mockResolvedValue({ decided: 2, ids: [1, 2] });
    const client = new QueryClient();
    const bar = (version: number) => <QueryClientProvider client={client}><BulkDecisionBar title="Decide several" rows={[{ id: 1, label: "One", version }, { id: 2, label: "Two", version }]}
      decisions={[{ key: "approve", label: "Approve", sendVersions: true }]} path={decision => `/admin/bulk/event-registrations/${decision}`} onDone={vi.fn()} /></QueryClientProvider>;
    const { rerender } = render(bar(1));
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "One" }));
    rerender(bar(2));
    fireEvent.click(screen.getByRole("checkbox", { name: "Two" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve (2)" }));
    await screen.findByText("Done: 2 decided.");
    expect(JSON.parse(staffRequest.mock.calls[0][1].body).versions).toEqual({ 1: 1, 2: 2 });
  });

  it("counts the next selection instead of repeating the last batch's result", async () => {
    staffRequest.mockResolvedValue({ decided: 2, ids: [1, 2] });
    mount();
    fireEvent.click(screen.getByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 1" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Accept (2)" }));
    expect(await screen.findByText("Done: 2 decided.")).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Request 3" }));
    expect(screen.queryByText("Done: 2 decided.")).toBeNull();
    expect(screen.getByText("1 selected")).toBeVisible();
  });

  it("stays out of the way with fewer than two waiting rows", () => {
    mount(vi.fn(), rows.slice(0, 1));
    expect(screen.queryByRole("button", { name: "Decide several at once" })).toBeNull();
  });
});
