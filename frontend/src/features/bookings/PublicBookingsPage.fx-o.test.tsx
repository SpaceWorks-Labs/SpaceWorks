import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { PublicBookingsPage } from "./PublicBookingsPage";

vi.mock("../../lib/tenant", () => ({
  useTenant: () => ({ mode: "central" }), useTenantPath: () => (part = "") => "/m/lab/" + part,
}));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));
vi.mock("./publicBookingsApi", () => ({ usePublicSpaces: () => ({ data: [{ public_token: "laser", name: "Laser room",
  description: "", location: "", kind: "machine", approval_mode: "instant" }] }) }));

const Resource = () => <p>Resource page {useLocation().pathname}</p>;
const show = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><Routes>
  <Route path="/m/:slug/bookings" element={<PublicBookingsPage />} /><Route path="/m/:slug/bookings/:resourceToken" element={<Resource />} />
</Routes></MemoryRouter>);

// screens-07 F5: the page that states the booking rules is the only one a time can be chosen on. Its sign-in panel
// and form are covered by the resource page's own tests.
it("sends Choose a time to the resource page, where the booking rules are", () => {
  show("/m/lab/bookings");
  expect(screen.getByRole("link", { name: "Choose a time" })).toHaveAttribute("href", "/m/lab/bookings/laser");
});

it("sends an older ?space= link to the same page", () => {
  show("/m/lab/bookings?space=laser");
  expect(screen.getByText("Resource page /m/lab/bookings/laser")).toBeVisible();
});
