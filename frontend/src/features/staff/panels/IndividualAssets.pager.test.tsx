import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { IndividualAssets } from "./InventoryPanelParts";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
const unit = (id: number) => ({ id, asset_tag: `U-${id}`, serial_number: "", status: "available", box: null, box_label: null, qr_code_id: null, qr_payload: null, notes: "", public_self_checkout_enabled: false });

it("pages a unit list longer than 24 so units 25+ can be seen and edited (UX-B 1.0.0)", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("page=2")
    ? { count: 30, results: Array.from({ length: 6 }, (_, i) => unit(25 + i)) }
    : { count: 30, results: Array.from({ length: 24 }, (_, i) => unit(1 + i)) });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <IndividualAssets productId={5} makerspaceId={7} refreshInventory={() => {}} /></QueryClientProvider>);
  expect((await screen.findAllByText("U-1")).length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("button", { name: /Next/ }));
  await waitFor(() => expect(screen.getAllByText("U-30").length).toBeGreaterThan(0));
  expect(request).toHaveBeenCalledWith("/admin/inventory/5/assets?page=2");
});

it("hides unit actions from a role that cannot edit inventory (decision 1092)", async () => {
  request.mockResolvedValue({ count: 1, results: [unit(1)] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <IndividualAssets productId={6} makerspaceId={7} refreshInventory={() => {}} canEdit={false} /></QueryClientProvider>);
  expect((await screen.findAllByText("U-1")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "Edit U-1" })).toBeNull();
  expect(screen.queryByRole("button", { name: "To fix" })).toBeNull();
});
