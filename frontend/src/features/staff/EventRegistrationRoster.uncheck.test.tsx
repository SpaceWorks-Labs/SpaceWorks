import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventRegistrationRoster } from "./EventRegistrationRoster";
import type { StaffEvent } from "./eventsApiTypes";

const mocks = vi.hoisted(() => ({ cancel: vi.fn(), reject: vi.fn(), correct: vi.fn(), pending: false, error: null as Error | null }));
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
vi.mock("./eventFeedbackApi", () => ({ useCorrectAttendance: () => ({ mutate: mocks.correct, reset: vi.fn(), isPending: false, error: null }) }));
vi.mock("./EventCheckInOperator", () => ({ EventCheckInOperator: () => null }));
vi.mock("./EventBadgeActions", () => ({ EventBadgeActions: () => null }));
// The desk badge panel reads the credentials API; its own tests cover it.
vi.mock("./eventBadges/DeskBadgeSwitch", () => ({ DeskBadgeSwitch: () => null }));
vi.mock("./eventCredentials/CredentialLostCardActions", () => ({ CredentialLostCardActions: () => null }));
vi.mock("./eventToolsApi", () => ({ useRestoreRegistration: () => ({ mutateAsync: vi.fn(), isPending: false, error: null }), offerCancellationUndo: vi.fn() }));
vi.mock("./EventRegistrationAnswers", () => ({ EventRegistrationAnswers: () => null }));
vi.mock("./EventRegisterMember", () => ({ EventRegisterMember: () => null }));
vi.mock("./PaymentReconcileActions", () => ({ PaymentReconcileActions: () => null }));
vi.mock("./eventRoster/RequoteRegistration", () => ({ RequoteRegistration: () => null }));

const event = { id: 3, status: "published", title: "Build night", registration_counts: {}, registration_requires_approval: false } as StaffEvent;
function show() {
  render(<QueryClientProvider client={new QueryClient()}><EventRegistrationRoster event={event} makerspaceId={7} offlineCheckInEnabled={false} /></QueryClientProvider>);
}
function row(status: string) {
  return screen.getAllByRole("row").find((item) => within(item).queryByText(status, { selector: "td" }))!;
}
beforeEach(() => { mocks.correct.mockReset(); });

it("r2 F5: Correct attendance on a roster row asks first, naming the guest, and undoes the check-in once", () => {
  show();
  fireEvent.click(within(row("attended")).getByRole("button", { name: "Correct attendance" }));
  expect(mocks.correct).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog", { name: "Undo this check-in?" });
  expect(dialog).toHaveTextContent("attended is marked as not attended.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Undo check-in" }));
  expect(mocks.correct).toHaveBeenCalledTimes(1);
  expect(mocks.correct.mock.calls[0][0]).toBe(3);
});
