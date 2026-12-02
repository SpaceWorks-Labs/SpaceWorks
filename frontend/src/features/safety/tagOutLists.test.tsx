import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SupervisedMachineSelect } from "../supervised-sessions/SupervisedMachineSelect";
import { TagOutPanel } from "./TagOutPanel";

// UX-B 1.0.0 open P2 (stale lists): a tag-out or release refreshes every list that shows the lock-out, not only the
// tag-out panel's own cache.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<typeof import("../../lib/api")>()), ...api }));

const row = { id: 3, reason: "Guard cracked", started_at: "2026-11-01T09:00:00Z", ended_at: null, started_by_name: "Sam", ended_by_name: null };
const free = { tagged_out: false, current: null, history: [], can_tag_out: true, can_release: true };
const held = { tagged_out: true, current: row, history: [row], can_tag_out: true, can_release: true };
let lockedOut = false;

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <TagOutPanel makerspaceId={1} machineId={4} />
    <SupervisedMachineSelect makerspaceId={1} value="" onChange={() => {}} />
  </QueryClientProvider>);
  return { invalidate };
}

beforeEach(() => {
  lockedOut = false;
  api.staffRequest.mockReset();
  api.memberRequest.mockReset();
  api.staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") { lockedOut = !lockedOut; return lockedOut ? held : free; }
    return lockedOut ? held : free;
  });
  api.memberRequest.mockImplementation(async () => ({ count: 1, next: null, previous: null, results: [
    { id: 4, name: "Laser", machine_type: { name: "Cutter", icon: "" }, image_url: null, status: "idle", usage_hours: "0", tagged_out: lockedOut }] }));
});

describe("tag-out refreshes the lists that show it", () => {
  it("marks the machine locked out in the supervised-session picker once tagged out", async () => {
    const { invalidate } = mount();
    expect(await screen.findByRole("option", { name: "Laser · Cutter" })).toBeInTheDocument();
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Guard cracked" } });
    fireEvent.click(screen.getByRole("button", { name: "Tag out machine" }));
    expect(await screen.findByRole("option", { name: "Laser · Cutter · locked out" })).toBeInTheDocument();
    // The space schedule's downtime layer, the downtime ledger and the viewer's own access banner are refreshed too.
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["schedule", 1] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-downtime", 4] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", 1, "machine-access"] });
  });

  it("clears the lock-out from the picker after the release is signed off", async () => {
    lockedOut = true;
    mount();
    expect(await screen.findByRole("option", { name: "Laser · Cutter · locked out" })).toBeInTheDocument();
    fireEvent.change(await screen.findByLabelText("Sign-off note"), { target: { value: "Guard replaced" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign off and release" }));
    await waitFor(() => expect(screen.getByRole("option", { name: "Laser · Cutter" })).toBeInTheDocument());
  });
});
