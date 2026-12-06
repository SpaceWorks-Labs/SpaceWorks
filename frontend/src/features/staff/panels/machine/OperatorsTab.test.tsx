import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { OperatorsTab } from "./OperatorsTab";

// UX-B 1.0.0 open P2: removing an operator is confirmed, names what they lose, and shows a refusal in the dialog.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../../lib/api")), staffRequest: request }));

const asha = { id: 1, user: 41, username: "asha", access_level: "manage", assigned_by_username: "kim", assigned_at: "2026-11-01T10:00:00Z" };

function routes(remove: () => Promise<unknown> = async () => undefined) {
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "DELETE") return remove();
    if (path.endsWith("/operator-candidates")) return [];
    if (path.endsWith("/machines/3/operators")) return [asha];
    throw new Error(`unexpected ${path}`);
  });
}

function setup() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <OperatorsTab machineId={3} canDelegate />
  </QueryClientProvider>);
}

async function openRemove() {
  await screen.findAllByText("asha");
  fireEvent.click(screen.getByRole("button", { name: "More actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name: /^Remove…/ }));
  return screen.getByRole("dialog", { name: "Remove asha?" });
}

beforeEach(() => { request.mockReset(); });

describe("machine operators tab", () => {
  it("asks before removing an operator and names the access they lose", async () => {
    routes();
    setup();
    const dialog = await openRemove();
    expect(dialog).toHaveTextContent("asha loses Manage access to this machine now. You can add them again later.");
    expect(request).not.toHaveBeenCalledWith("/admin/machines/3/operators/41", { method: "DELETE" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machines/3/operators/41", { method: "DELETE" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("sends nothing when cancelled", async () => {
    routes();
    setup();
    fireEvent.click(within(await openRemove()).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(request).not.toHaveBeenCalledWith(expect.anything(), { method: "DELETE" });
  });

  it("shows a refusal inside the dialog and keeps the operator listed", async () => {
    const { StructuredApiError } = await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api");
    routes(async () => { throw new StructuredApiError(403, { detail: "You cannot remove an operator above your own access level." }); });
    setup();
    const dialog = await openRemove();
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await within(dialog).findByText("You cannot remove an operator above your own access level.")).toBeVisible();
    expect(screen.getAllByText("asha").length).toBeGreaterThan(0);
  });
});
