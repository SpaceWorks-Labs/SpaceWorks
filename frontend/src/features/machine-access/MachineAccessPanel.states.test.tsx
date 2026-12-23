import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { MachineAccessPanel } from "./MachineAccessPanel";

// UI-EDIT-A 1.0.0 (decision 1121): the access grant's edit (revoke) in each grant state.
vi.mock("../../lib/api", () => ({ staffRequest: vi.fn(), memberRequest: vi.fn() }));
const grant = { id: 5, member: 11, member_name: "Asha", machine: null, machine_name: null, machine_type: 3, machine_type_name: "Laser",
  granted_by_name: "Boss", granted_at: "2026-11-01T00:00:00Z", expires_at: null, note: "", source: "staff", revoked_at: null, status: "live" };
const targets = { types: [{ id: 3, name: "Laser" }], machines: [] };
function show(row: Record<string, unknown>, revoke?: () => Promise<unknown>) {
  vi.mocked(staffRequest).mockImplementation(async (path: string, options?: { method?: string }) => path.includes("/revoke") && options?.method === "POST"
    ? (revoke ? revoke() : { ...row, status: "revoked" }) : { count: 1, next: null, previous: null, results: [row] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <MachineAccessPanel makerspaceId={2} targets={targets} /></QueryClientProvider>);
}
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

describe("revoking access by grant state", () => {
  it("a live grant warns the member loses access now", async () => {
    show(grant);
    fireEvent.click(await screen.findByRole("button", { name: "Revoke access" }));
    expect(await screen.findByText("The member can no longer use this machine, starting now. A session they are running stops. The record stays in history.")).toBeInTheDocument();
  });

  it("an expired grant says it already ended and revoking only records the withdrawal", async () => {
    show({ ...grant, status: "expired", expires_at: "2026-11-02T00:00:00Z" });
    fireEvent.click(await screen.findByRole("button", { name: "Revoke access" }));
    expect(await screen.findByText(/This access has already ended\. Revoking it records that it was withdrawn/)).toBeInTheDocument();
  });

  it("a revoked grant offers no revoke at all", async () => {
    show({ ...grant, status: "revoked", revoked_at: "2026-11-03T00:00:00Z" });
    expect((await screen.findAllByText(/Asha/)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Revoke access" })).not.toBeInTheDocument();
  });

  it("shows a refused revoke once, inside the dialog", async () => {
    show(grant, () => Promise.reject(new StructuredApiError(409, { code: "invalid_transition", detail: "Already revoked." })));
    fireEvent.click(await screen.findByRole("button", { name: "Revoke access" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Left the space" } });
    fireEvent.click(await screen.findByRole("button", { name: "Revoke" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("Already revoked.")).toBeInTheDocument();
    expect(screen.getAllByText("Already revoked.")).toHaveLength(1);
  });
});
