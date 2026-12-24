import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { ModulePurgeDrawer } from "./ModulePurgeDrawer";

vi.mock("../../../lib/api", async original => ({
  ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn(),
}));

it("loads row counts before enabling typed confirmation", async () => {
  const request = vi.mocked(staffRequest);
  const plans = [{ key: "bookings", summary: "Reservation history", installed: false },
    { key: "membership", summary: "Membership history", installed: true }];
  request.mockImplementation(async (path, options) => {
    if (options?.method === "POST") return { key: "bookings", counts: { bookings: 2 } } as never;
    return { plans, preview: path.endsWith("?key=bookings") ? { key: "bookings", counts: { "bookings.Booking": 2, "bookings.BookingSpaceStaffGrant": 3, "bookings.BookingLoanContext": 4 },
      private_keys: 0, public_keys: 0, pending_shop_charges: 0 } : null } as never;
  });
  render(<QueryClientProvider client={new QueryClient()}><ModulePurgeDrawer spaceId={17} name="Lab"
    labels={{ bookings: "Bookings", membership: "Membership" }} onClose={vi.fn()} /></QueryClientProvider>);
  expect(screen.queryByRole("button", { name: "Purge module data…" })).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Preview purge of Bookings" }));
  const preview = await screen.findByRole("region", { name: "Purge preview" });
  expect(await within(preview).findByText("Bookings")).toBeVisible();
  // screens-04 L5: no Python class name on the screen; what has no name of its own is counted under its area.
  expect(within(preview).getByText("Bookings: other records")).toBeVisible();
  expect(within(preview).getByText("7")).toBeVisible();
  expect(within(preview).queryByText(/staff grant|loan context/i)).toBeNull();
  expect(within(preview).getByRole("heading", { name: "Purge preview for Bookings" })).toHaveFocus(); // screens-04 F30
  expect(within(preview).getByText("2")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Preview purge of Membership" })).toBeNull();
  fireEvent.click(within(preview).getByRole("button", { name: "Purge module data…" }));
  const confirm = await screen.findByRole("dialog", { name: "Purge Bookings data" });
  const submit = within(confirm).getByRole("button", { name: "Purge for good" });
  expect(submit).toBeDisabled();
  fireEvent.change(within(confirm).getByRole("textbox"), { target: { value: "bookings" } });
  fireEvent.click(submit);
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/spaces/17/module-purge",
    { method: "POST", body: JSON.stringify({ key: "bookings", confirm: "bookings" }) }, "platform"));
});
