import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): a wrong or refused QR left /checkout with a disabled "Scan QR" button and a raw
// error; only a reload got the member out. Now the footer offers "Scan again".
const state = vi.hoisted(() => ({ preview: vi.fn(), checkout: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(),
  getAccessToken: () => "token", refreshAccessToken: vi.fn(async () => true), tenantPublicRequest: state.preview }));
vi.mock("../../lib/tenant", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", slug: "lab", bootstrap: { makerspace: { id: 7, name: "Lab" }, branding: {}, modules: [], features: ["inventory.self_checkout"] } }),
  useTenantPath: () => (part = "") => `/${part}`,
}));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined, isLoading: false, isError: false }) }));
vi.mock("./selfCheckoutApi", async importOriginal => ({ ...await importOriginal<typeof import("./selfCheckoutApi")>(), checkoutTool: state.checkout }));
vi.mock("./PublicEvidenceUpload", () => ({ PublicEvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) =>
  <button type="button" onClick={() => onUploaded(41)}>Add photo</button> }));
vi.mock("../../components/ui/QrScanner", () => ({ default: ({ onScan }: { onScan: (value: string) => void }) =>
  <button type="button" onClick={() => onScan("bad-qr")}>Fake scan</button> }));
vi.mock("../../components/SiteFooter", () => ({ SiteFooter: () => null }));

import { StructuredApiError } from "../../lib/api";
import { PublicSelfCheckoutPage } from "./PublicSelfCheckoutPage";

beforeEach(() => { state.preview.mockReset(); state.checkout.mockReset(); });

it("offers a new scan after the kit preview refuses the QR", async () => {
  state.preview.mockRejectedValueOnce(new StructuredApiError(404, { detail: "That QR is not a tool here." }))
    .mockResolvedValue({ components: [] });
  state.checkout.mockResolvedValue({ status: "checked_out", public_token: "tok", items: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><PublicSelfCheckoutPage /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Add photo" }));
  fireEvent.click(screen.getByRole("button", { name: "Scan QR" }));
  fireEvent.click(screen.getByRole("button", { name: "Fake scan" }));
  const again = await screen.findByRole("button", { name: "Scan again" });
  expect(again).toBeEnabled();
  expect(again).not.toHaveAttribute("aria-disabled");
  expect(screen.getByText("That QR is not a tool here.")).toBeVisible();
  fireEvent.click(again);
  fireEvent.click(screen.getByRole("button", { name: "Fake scan" }));
  await waitFor(() => expect(state.checkout).toHaveBeenCalledTimes(1));
});
