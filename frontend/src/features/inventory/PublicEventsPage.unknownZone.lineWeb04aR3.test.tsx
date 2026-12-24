/** line-web-04a-r3 F3: an event zone the browser does not know never breaks the list, and the shared formatters never throw. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { PublicEventsPage } from "./PublicEventsPage";
import { TenantProvider } from "../../lib/tenant";
import { formatDate, formatDateTime, formatTime } from "../../lib/format";
import { formatEventDateTime } from "../events/formatEventDateTime";

const { tenantPublicRequest } = vi.hoisted(() => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), tenantPublicRequest }));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined }) }));

it("lists an event whose zone name the browser does not know", async () => {
  tenantPublicRequest.mockResolvedValue([{ public_token: "fair", title: "Maker Fair", description: "", starts_at: "2099-11-01T10:00:00Z",
    ends_at: "2099-11-01T12:00:00Z", timezone_name: "Not/AZone", location: "Lab", capacity: 5, availability: "Available", payment_amount: "0",
    currency: "inr", registration_requires_approval: false, registration_open: true, effective_registration_cutoff_at: null, image_url: null,
    status: "published", custom_form: null, series: null }]);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/events"]}>
    <TenantProvider><Routes><Route path="/m/:slug/events" element={<PublicEventsPage />} /></Routes></TenantProvider></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Maker Fair", { selector: ".title-section" })).toBeInTheDocument();
});

it("formats with an unknown zone instead of throwing RangeError", () => {
  for (const format of [() => formatDate("2099-11-01T10:00:00Z", { dateStyle: "long", timeZone: "Not/AZone" }),
    () => formatTime("2099-11-01T10:00:00Z", { timeStyle: "short", timeZone: "Not/AZone" }),
    () => formatDateTime("2099-11-01T10:00:00Z", { dateStyle: "medium", timeStyle: "short", timeZone: "Not/AZone" }),
    () => formatEventDateTime("2099-11-01T10:00:00Z", "Not/AZone")]) expect(format).not.toThrow();
});
