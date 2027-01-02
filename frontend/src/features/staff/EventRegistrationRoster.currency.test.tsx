import { fireEvent, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));
vi.mock("./EventCheckInOperator", () => ({ EventCheckInOperator: () => null }));

import { EventRegistrationRoster } from "./EventRegistrationRoster";
import type { StaffEvent } from "./eventsApiTypes";
import { renderStaffPanel } from "./staffPanelTestkit";

it("shows ticket prices in the event's own currency when staff register someone (screens-01a-r2 F9)", async () => {
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("/ticket-types/")
    ? { count: 1, next: null, results: [{ id: 4, name: "Day pass", amount: "12.50", audience: "account", is_active: true }] }
    : { count: 0, next: null, previous: null, results: [] }));
  const event = { id: 3, status: "published", title: "Build night", currency: "eur", registration_open: true, registration_counts: {},
    registration_audience: "accounts", ticketing_features: ["events.ticket_types"], custom_form: null } as unknown as StaffEvent;
  renderStaffPanel(<EventRegistrationRoster event={event} makerspaceId={7} offlineCheckInEnabled={false} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add registration" }));
  expect(await screen.findByRole("option", { name: /Day pass · €12\.50/ })).toBeInTheDocument();
});
