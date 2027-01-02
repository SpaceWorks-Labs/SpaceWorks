import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventRegistrationRoster } from "./EventRegistrationRoster";
import type { StaffEvent } from "./eventsApiTypes";

const mocks = vi.hoisted(() => ({ cancel: vi.fn(), reject: vi.fn(), pending: false, error: null as Error | null }));
vi.mock("./eventsApi", () => {
  const idle = () => ({ mutate: vi.fn(), isPending: false, error: null });
  return {
    useEventRegistrations: () => ({ data: { count: 6, previous: null, next: null, results:
      ["pending_approval", "registered", "waitlisted", "attended", "rejected", "cancelled"].map((status, id) => ({
        id, name: status, status, email: "", phone: "", payment: null,
      })),
    } }),
    useApproveEventRegistration: idle, useRejectEventRegistration: () => ({ ...idle(), mutate: mocks.reject, reset: vi.fn() }),
    usePromoteEventRegistration: idle, useMarkEventAttended: idle,
    useCancelEventRegistration: () => ({ mutate: mocks.cancel, isPending: mocks.pending, variables: 1, error: mocks.error }),
  };
});
vi.mock("./eventFeedbackApi", () => ({ useCorrectAttendance: () => ({ isPending: false, error: null }) }));
vi.mock("./EventCheckInOperator", () => ({ EventCheckInOperator: () => null }));
vi.mock("./EventBadgeActions", () => ({ EventBadgeActions: () => null }));
// The desk badge panel reads the credentials API; its own tests cover it.
vi.mock("./eventBadges/DeskBadgeSwitch", () => ({ DeskBadgeSwitch: () => null }));
vi.mock("./eventCredentials/CredentialLostCardActions", () => ({ CredentialLostCardActions: () => null }));
vi.mock("./eventToolsApi", () => ({ useRestoreRegistration: () => ({ mutateAsync: vi.fn(), isPending: false, error: null }), offerCancellationUndo: vi.fn() }));
vi.mock("./EventRegistrationAnswers", () => ({ EventRegistrationAnswers: () => null }));
vi.mock("./EventRegisterMember", () => ({ EventRegisterMember: () => null }));
vi.mock("./PaymentReconcileActions", () => ({ PaymentReconcileActions: () => null }));

const event = { id: 3, status: "published", title: "Build night", registration_counts: {}, registration_requires_approval: false } as StaffEvent;
function show() {
  render(<QueryClientProvider client={new QueryClient()}><EventRegistrationRoster event={event} makerspaceId={7} offlineCheckInEnabled={false} /></QueryClientProvider>);
}
function row(status: string) {
  return screen.getAllByRole("row").find((item) => within(item).queryByText(status, { selector: "td" }))!;
}
beforeEach(() => { mocks.cancel.mockReset(); mocks.reject.mockReset(); mocks.pending = false; mocks.error = null; });

describe("staff roster cancellation", () => {
  it("confirms a rejection and tells staff that the registrant will be notified", async () => {
    show();
    fireEvent.click(within(row("pending_approval")).getByRole("button", { name: "Reject" }));
    expect(mocks.reject).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog", { name: "Turn down registration" });
    expect(within(dialog).getByText(/will be told their registration for Build night/)).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn down" }));
    expect(mocks.reject).toHaveBeenCalledWith(0, expect.objectContaining({ onSuccess: expect.any(Function) }));
  });

  it("offers cancellation for all live registration states and posts the selected id", () => {
    show();
    expect(screen.getAllByRole("button", { name: "Cancel registration" })).toHaveLength(3);
    fireEvent.click(within(row("registered")).getByRole("button", { name: "Cancel registration" }));
    expect(mocks.cancel).toHaveBeenCalledWith(1, expect.objectContaining({ onSuccess: expect.any(Function) }));
    for (const status of ["attended", "rejected", "cancelled"]) {
      expect(within(row(status)).queryByRole("button", { name: "Cancel registration" })).toBeNull();
    }
  });

  it("disables only the pending row and displays its cancellation error", () => {
    mocks.pending = true;
    mocks.error = new Error("Cannot cancel this registration.");
    show();
    expect(within(row("registered")).getByRole("button", { name: "Cancel registration" })).toBeDisabled();
    expect(within(row("waitlisted")).getByRole("button", { name: "Cancel registration" })).toBeEnabled();
    expect(within(row("registered")).getByRole("alert")).toHaveTextContent("Cannot cancel this registration.");
  });
});
