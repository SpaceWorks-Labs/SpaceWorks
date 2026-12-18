import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { bootstrapTenant, StructuredApiError } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { PrintRequestAlias } from "./PrintRequestAlias";

vi.mock("../../lib/runtimeConfig", async original => ({
  ...await original<typeof import("../../lib/runtimeConfig")>(), configuredOriginBootstrap: () => true, configuredTenantToken: () => "",
}));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), bootstrapTenant: vi.fn() }));
vi.mock("../printing/PublicPrintRequestPage", () => ({ PublicPrintRequestPage: () => <p>Print form</p> }));

it("shows retry for an origin bootstrap failure on the space's custom domain", async () => {
  const bootstrap = vi.mocked(bootstrapTenant);
  bootstrap.mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable" }));
  render(<QueryClientProvider client={new QueryClient()}><TenantProvider><MemoryRouter initialEntries={["/print"]}>
    <Routes><Route path="/print" element={<PrintRequestAlias />} /></Routes>
  </MemoryRouter></TenantProvider></QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not open the print form.");
  fireEvent.click(screen.getByRole("button", { name: /try again|retry/i }));
  await waitFor(() => expect(bootstrap).toHaveBeenCalledTimes(2));
});
