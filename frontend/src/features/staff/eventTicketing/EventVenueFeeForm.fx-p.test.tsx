import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { EventVenueFeeForm } from "./EventVenueFeeForm";

vi.mock("../../../lib/api", async original => ({
  ...(await original<object>()),
  staffRequest: async (path: string) => {
    if (path.includes("venue-fee")) {
      return {
        id: 1, payer: 2, payer_name: "Event host", mode: "inherit", basis: "flat", amount: null,
        status: "configured", quote_total: "25.00", currency: "EUR", last_charge_error: "venue_room_already_booked",
        charge_retry_blocked: true, organization: null, room: null,
      };
    }
    if (path.includes("event-room-choices")) return { results: [] };
    return { id: 4, makerspace_id: 3, title: "Meetup", staff_permissions: [] };
  },
}));

it("announces a charge blocked by a room clash and leaves the fee editable", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><EventVenueFeeForm eventId={4} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/room is already booked/)).toHaveAttribute("role", "status");
  expect(screen.getByRole("button", { name: "Charge now" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Save venue fee" })).toBeEnabled();
  // Charging someone asks first, with who and how much (screens-03 F16).
  fireEvent.click(screen.getByRole("button", { name: "Charge now" }));
  expect(screen.getByText(/Event host owes €25.00 at once/)).toBeVisible();
});
