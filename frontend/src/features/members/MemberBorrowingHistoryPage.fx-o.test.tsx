import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { MemberBorrowingHistoryPage } from "./MemberBorrowingHistoryPage";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api")>(), memberRequest: request, getAccessToken: () => "token",
}));
vi.mock("../../lib/api/sessionTokens", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api/sessionTokens")>(), getSessionOwner: () => "8",
}));
vi.mock("../../lib/tenant", () => ({
  useTenant: () => ({ mode: "central" }), useTenantPath: () => (part = "") => "/m/lab/" + part,
}));
vi.mock("../inventory/usePublicInventory", () => ({
  useTenantBootstrap: () => ({ data: { makerspace: { id: 3, name: "The Lab" }, branding: {}, modules: ["request_workflow"], features: ["loans.enabled"] } }),
}));
vi.mock("./MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Sign in to borrow</p> }));

it.each(["restricted", "suspended"])("shows payments and the %s account state in history", async status => {
  request.mockImplementation((path: string) => path === "/auth/me"
    ? Promise.reject(new StructuredApiError(401, { code: "account_" + status }))
    : Promise.resolve({ count: 0, results: [] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/loans/history"]}><Routes>
    <Route path="/m/:slug/member/loans/history" element={<MemberBorrowingHistoryPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(new RegExp("Your account is " + status))).toBeVisible();
  expect(screen.getByRole("link", { name: "Payments & receipts" })).toHaveAttribute("href", "/m/lab/member/payments");
  expect(screen.queryByText("Sign in to borrow")).toBeNull();
});
