// persona-fx-public r2 F10: the error copy fix on the space home had no test that fails without it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

const { tenant, query } = vi.hoisted(() => ({ tenant: vi.fn(), query: vi.fn() }));
vi.mock("../../lib/tenant", async (importOriginal) => ({ ...await importOriginal<typeof import("../../lib/tenant")>(), useTenant: tenant, useOptionalTenant: tenant }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: query }));
vi.mock("./MakerspacePage", () => ({ MakerspacePage: () => <h1>Space home</h1> }));

import { StructuredApiError } from "../../lib/api";
import { FamilyHome } from "./FamilyHome";

const refetch = vi.fn();
function show(error: unknown) {
  tenant.mockReturnValue({ mode: "central", bootstrap: null });
  query.mockReturnValue({ data: undefined, error, isLoading: false, refetch });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/m/chess"]}><Routes>
    <Route path="/m/:slug" element={<FamilyHome />} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

beforeEach(() => vi.clearAllMocks());

it("names a refused space without showing the server's text", () => {
  show(new StructuredApiError(403, { detail: "raw detail" }));
  expect(screen.getByRole("heading", { level: 1, name: "This space isn't available" })).toBeVisible();
  expect(screen.queryByText(/raw detail/)).toBeNull();
});

it("says an outage is an outage and offers Retry", () => {
  show(new StructuredApiError(503, { detail: "raw detail" }));
  expect(screen.getByRole("heading", { level: 1, name: "We couldn't load this space" })).toBeVisible();
  expect(screen.getByRole("button", { name: /try again|retry/i })).toBeInTheDocument();
  expect(screen.queryByText(/raw detail/)).toBeNull();
});
