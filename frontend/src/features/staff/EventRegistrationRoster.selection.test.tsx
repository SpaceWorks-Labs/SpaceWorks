import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventRegistrationRoster } from "./EventRegistrationRoster";
import type { StaffEvent } from "./eventsApiTypes";

vi.mock("./eventsApi", () => {
  const idle = () => ({ mutate: vi.fn(), isPending: false, error: null, reset: vi.fn() });
  return {
    useEventRegistrations: () => ({ data: { count: 30, previous: null, next: "n", results: [
      { id: 1, name: "Ada", status: "registered", email: "ada@example.org", phone: "", payment: null },
      { id: 2, name: "Walk-in", status: "registered", email: "", phone: "", payment: null },
    ] } }),
    useApproveEventRegistration: idle, useRejectEventRegistration: idle, usePromoteEventRegistration: idle,
    useMarkEventAttended: idle, useCancelEventRegistration: idle,
  };
});
vi.mock("./eventFeedbackApi", () => ({ useCorrectAttendance: () => ({ isPending: false, error: null }) }));
vi.mock("./EventCheckInOperator", () => ({ EventCheckInOperator: () => null }));
vi.mock("./EventBadgeActions", () => ({ EventBadgeActions: () => null }));
vi.mock("./eventBadges/DeskBadgeSwitch", () => ({ DeskBadgeSwitch: ({ registrationIds }: { registrationIds: number[] }) => <p>Selected: {registrationIds.join(",") || "none"}</p> }));
vi.mock("./eventCredentials/CredentialLostCardActions", () => ({ CredentialLostCardActions: () => null }));
vi.mock("./eventToolsApi", () => ({ useRestoreRegistration: () => ({ mutateAsync: vi.fn(), isPending: false, error: null }), offerCancellationUndo: vi.fn() }));
vi.mock("./EventRegistrationAnswers", () => ({ EventRegistrationAnswers: () => null }));
vi.mock("./EventRegisterMember", () => ({ EventRegisterMember: () => null }));
vi.mock("./PaymentReconcileActions", () => ({ PaymentReconcileActions: () => null }));
vi.mock("./eventEquipment/EventEquipmentPlanner", () => ({ EventEquipmentPlanner: () => null }));
vi.mock("./EventPanelPager", () => ({ EventPanelPager: ({ setPage }: { setPage: (page: number) => void }) => <button type="button" onClick={() => setPage(2)}>Page 2</button> }));

const event = { id: 3, status: "published", title: "Build night", registration_counts: {}, registration_requires_approval: false } as StaffEvent;
const show = () => render(<QueryClientProvider client={new QueryClient()}><EventRegistrationRoster event={event} makerspaceId={7} offlineCheckInEnabled={false} /></QueryClientProvider>);

it("P6-F4: a badge selection is cleared when the page changes, so a batch never holds guests off screen", () => {
  show();
  fireEvent.click(screen.getByRole("checkbox", { name: "Select Ada for a badge" }));
  expect(screen.getByText("Selected: 1")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Page 2" }));
  expect(screen.getByText("Selected: none")).toBeInTheDocument();
});

it("P6-F5: a registration without email or phone renders no empty mailto or tel link", () => {
  const { container } = show();
  expect(container.querySelectorAll('a[href="tel:"]')).toHaveLength(0);
  expect(container.querySelectorAll('a[href="mailto:"]')).toHaveLength(0);
  expect(screen.getByRole("link", { name: "ada@example.org" })).toHaveAttribute("href", "mailto:ada@example.org");
});
