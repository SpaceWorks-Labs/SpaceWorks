import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { announcerRegion } from "../../../test/announcer";
import { GuestPassIssueDialog } from "./GuestPassIssueDialog";

const api = vi.hoisted(() => ({
  products: vi.fn(async () => [{ id: 3, name: "Day pass", amount: "10.00", currency: "usd", is_active: true, archived_at: null }]),
  sell: vi.fn(async () => ({ pass_id: 1, status: "pending", payment_id: 8, payment_status: "pending", amount: "10.00", currency: "usd" })),
  issue: vi.fn(),
}));
vi.mock("../api", async importOriginal => ({ ...await importOriginal<typeof import("../api")>(),
  guestStaffApi: { products: api.products, sell: api.sell, issue: api.issue } }));

// Decision 2178: "Day pass recorded" mounted with its own status region, so screen readers never read it.
it("reads a recorded sale through the dialog region mounted before it", async () => {
  render(<QueryClientProvider client={new QueryClient()}><GuestPassIssueDialog makerspaceId={4} mode="sell" onClose={() => {}} /></QueryClientProvider>);
  fireEvent.change(screen.getByRole("textbox", { name: /Guest's e-mail or account number/ }), { target: { value: "guest@example.test" } });
  await screen.findByRole("combobox");
  const region = announcerRegion(screen.getByRole("dialog"));
  expect(region).toBeEmptyDOMElement();
  fireEvent.click(screen.getByRole("button", { name: "Record sale" }));
  await waitFor(() => expect(region).toHaveTextContent(/^Day pass recorded\. .+ is owed\./));
  expect(region.isConnected).toBe(true);
  expect(api.sell).toHaveBeenCalledWith(4, expect.objectContaining({ product_id: 3, holder_email: "guest@example.test" }));
});
