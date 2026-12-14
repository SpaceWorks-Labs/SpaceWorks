import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { PublicBookingsPage } from "./PublicBookingsPage";

vi.mock("../../lib/tenant", () => ({
  useTenant: () => ({ mode: "central" }), useTenantPath: () => (part = "") => "/m/lab/" + part,
}));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("../shop/useShopSpace", () => ({ useMemberSession: () => ["anonymous", vi.fn()] }));
vi.mock("./publicBookingsApi", () => ({ usePublicSpaces: () => ({ data: [{ public_token: "laser", name: "Laser room",
  description: "", location: "", kind: "machine", approval_mode: "instant" }] }) }));
vi.mock("./AvailabilityCalendar", () => ({ AvailabilityCalendar: () => null }));
vi.mock("./PublicBookingForm", () => ({ PublicBookingForm: () => <p>Booking form fields</p> }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to book</p> }));

it("puts the sign-in panel in a resource selected on the public bookings list", () => {
  render(<MemoryRouter initialEntries={["/m/lab/bookings?space=laser"]}><PublicBookingsPage /></MemoryRouter>);
  if (!screen.queryByText("Sign in to book")) {
    const open = screen.queryByRole("button", { name: "Choose a time" });
    if (open) fireEvent.click(open);
  }
  expect(screen.getByText("Sign in to book")).toBeVisible();
  expect(screen.queryByText("Booking form fields")).toBeNull();
});
