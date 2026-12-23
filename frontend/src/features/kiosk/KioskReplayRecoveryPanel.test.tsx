import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { expectNoA11yViolations } from "../../test/axe";
import { failedReplay } from "./recoveryTestFixtures";
import { recoveryPath } from "./useKioskReplays";
import { KioskReplayRecoveryPanel } from "./KioskReplayRecoveryPanel";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));
const api = vi.mocked(staffRequest);
const list = { count: 1, next: null, previous: null, results: [failedReplay] };

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidation = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}><KioskReplayRecoveryPanel makerspaceId={1} /></QueryClientProvider>), client, invalidation };
}
async function selectFailure() {
  fireEvent.click(await screen.findByRole("button", { name: /Issue request · Front desk/ }));
  await screen.findByText("Use the current active QR. Ask a manager to replace a revoked QR if needed.");
}

describe("Failed kiosk recovery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.mockImplementation(async (path) => path === recoveryPath(failedReplay.id) ? failedReplay : list);
  });

  it("loads scoped details, guidance and evidence with accessible controls", async () => {
    const view = show();
    await selectFailure();
    expect(screen.getByText(/Predecessor preceding · succeeded/)).toBeTruthy();
    api.mockResolvedValueOnce({ url: "https://storage.test/signed" });
    fireEvent.click(screen.getByRole("button", { name: "Preview failed evidence" }));
    expect(await screen.findByRole("link", { name: "Open failed evidence photo" })).toHaveAttribute("href", "https://storage.test/signed");
    expect(api).toHaveBeenCalledWith("/admin/evidence/9");
    await expectNoA11yViolations(view.container);
  });

  it("names the tool and the borrower and never shows a raw failure code (persona-fx-lending F10)", async () => {
    const named = { ...failedReplay, failure_code: "request_state_changed", subject_summary: { borrower: "Ada Lovelace", items: ["Cordless drill"] } };
    api.mockImplementation(async (path) => path === recoveryPath(failedReplay.id) ? named : { ...list, results: [named] });
    show();
    expect(await screen.findByText("Tool: Cordless drill · Borrower: Ada Lovelace")).toBeVisible();
    expect(screen.queryByText(/request_state_changed/)).toBeNull();
  });

  it("keeps the visible review and close actions in the accessible name with the failure identity", async () => {
    show();
    const review = await screen.findByRole("button", { name: "Review Issue request · Front desk · Wrong or retired QR label" });
    expect(review).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(review);
    const close = await screen.findByRole("button", { name: "Close details Issue request · Front desk · Wrong or retired QR label" });
    expect(close).toHaveAttribute("aria-expanded", "true");
    await screen.findByRole("button", { name: "Preview failed evidence" });
    fireEvent.click(close);
    expect(screen.getByRole("button", { name: "Review Issue request · Front desk · Wrong or retired QR label" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Preview failed evidence" })).not.toBeInTheDocument();
  });

  it("hides preview without permission", async () => {
    api.mockImplementation(async (path) => path === recoveryPath(failedReplay.id) ? { ...failedReplay, can_view_evidence: false } : list);
    show(); await selectFailure();
    expect(screen.queryByRole("button", { name: "Preview failed evidence" })).toBeNull();
  });

  it("offers Retry when the details fail to load, instead of blaming permissions (screens-09 F19)", async () => {
    api.mockImplementation(async (path) => { if (path === recoveryPath(failedReplay.id)) throw new StructuredApiError(500, {}); return list; });
    show(); fireEvent.click(await screen.findByRole("button", { name: /Issue request · Front desk/ }));
    expect(await screen.findByRole("alert")).not.toHaveTextContent("permissions");
    expect(screen.getByRole("button", { name: /retry|try again/i })).toBeVisible();
  });

  it("reports expired evidence without opening storage", async () => {
    show(); await selectFailure();
    api.mockRejectedValueOnce(new StructuredApiError(410, { object_expired_at: "2026-10-09T10:00:00Z" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview failed evidence" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("under retention policy");
    expect(screen.queryByRole("link", { name: "Open failed evidence photo" })).toBeNull();
  });

  it("requires explicit confirmation and invalidates recovery and handover queues", async () => {
    const { invalidation } = show(); await selectFailure();
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge — no change occurred" }));
    expect(api.mock.calls.some(([path]) => path.endsWith("resolve/"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.mock.calls.some(([path]) => path.endsWith("resolve/"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge — no change occurred" }));
    api.mockImplementation(async (path) => path.endsWith("resolve/") || path === recoveryPath(failedReplay.id)
      ? { ...failedReplay, resolution_code: "acknowledged_no_change", resolved_by_display: "Reviewer" } : list);
    fireEvent.click(screen.getByRole("button", { name: "Confirm acknowledgement" }));
    await screen.findByText(/Resolved: Acknowledged, no change/);
    expect(api).toHaveBeenCalledWith(`${recoveryPath(failedReplay.id)}resolve/`, {
      method: "POST", body: JSON.stringify({ resolution_code: "acknowledged_no_change" }),
    });
    for (const key of [["kiosk-replays", 1], ["kiosk-replay", failedReplay.id], ["accepted", 1], ["active", 1], ["direct-loans", 1]]) {
      expect(invalidation).toHaveBeenCalledWith({ queryKey: key });
    }
  });

  it("preserves an unresolved failure when review is refused", async () => {
    show(); await selectFailure();
    api.mockRejectedValueOnce(new Error("permission changed"));
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge — no change occurred" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm acknowledgement" }));
    await screen.findByRole("alert");
    expect(screen.queryByText(/Resolved:/)).toBeNull();
  });

  it("uses server next/previous and resets page for resolution filters", async () => {
    api.mockResolvedValue({ ...list, count: 25, next: "server-next" });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/admin/makerspace/1/kiosk-replays/?resolution=unresolved&page=2"));
    fireEvent.change(screen.getByLabelText("Recovery status"), { target: { value: "resolved" } });
    await waitFor(() => expect(api).toHaveBeenCalledWith("/admin/makerspace/1/kiosk-replays/?resolution=resolved&page=1"));
  });

  it("keeps the filter reachable when another filter has no failures", async () => {
    show();
    await screen.findByRole("button", { name: /Issue request · Front desk/ });
    api.mockResolvedValueOnce({ ...list, count: 0, results: [] });
    fireEvent.change(screen.getByLabelText("Recovery status"), { target: { value: "resolved" } });
    await screen.findByText("No retained failures in this view.");
    expect(screen.getByLabelText("Recovery status")).toBeVisible();
  });

  it("shows loading, empty and error states", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    show(); expect(screen.getByText("Loading failed handovers…")).toBeTruthy();
    finish({ ...list, count: 0, results: [] });
    // Nothing unresolved: the section folds to its "· 0" heading and opens on demand.
    fireEvent.click(await screen.findByRole("button", { name: /Failed kiosk handovers · 0/ }));
    await screen.findByText("No retained failures in this view.");
    const refusal = new StructuredApiError(403, { code: "permission_denied", detail: "Access refused." });
    api.mockRejectedValueOnce(refusal);
    fireEvent.change(screen.getByLabelText("Recovery status"), { target: { value: "all" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Access refused.");
    expect({ status: refusal.status, code: refusal.code }).toEqual({ status: 403, code: "permission_denied" });
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(screen.queryByText(/try again|temporarily unavailable/i)).toBeNull();
  });
});
