// screens-05-r2 F14: a closed shop, a dead app request and a failed certification list all leave a way on.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { TenantProvider } from "../../lib/tenant";
import { OAuthConsentPage } from "./apiAccess/OAuthConsentPage";
import { MemberCertifications } from "./MemberCertifications";
import { MemberShopOrdersPage } from "./shopOrders/MemberShopOrdersPage";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest }));
vi.mock("../inventory/usePublicInventory", async original => ({ ...await original<object>(),
  useTenantBootstrap: () => ({ data: { makerspace: { id: 7, slug: "lab", name: "Lab" }, modules: [], features: [] }, isLoading: false, error: null, refetch: vi.fn() }) }));
beforeEach(() => { memberRequest.mockReset(); });

const show = (ui: React.ReactElement, path = "/") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[path]}><TenantProvider>{ui}</TenantProvider></MemoryRouter></QueryClientProvider>);

it("shop orders of a space without a shop lead back to the member area (F29)", () => {
  show(<Routes><Route path="/m/:slug/member/shop-orders" element={<MemberShopOrdersPage />} /></Routes>, "/m/lab/member/shop-orders");
  expect(screen.getByRole("alert")).toHaveTextContent("This shop is not available.");
  expect(screen.getByRole("link", { name: "Member area" })).toHaveAttribute("href", "/m/lab/member");
});

it("an app request that is not valid leads to the account (F29)", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(400, { detail: "This app request is not valid." }));
  show(<OAuthConsentPage />, "/oauth/authorize?client_id=x");
  expect(await screen.findByRole("link", { name: "Go to your account" })).toHaveAttribute("href", "/member");
});

it("certifications that failed to load offer another try (F31)", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(500, { detail: "Broken" }));
  show(<MemberCertifications makerspaceId={7} />);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
});
