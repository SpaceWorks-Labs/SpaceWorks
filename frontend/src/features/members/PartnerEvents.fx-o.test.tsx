import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PartnerEvents } from "./PartnerEvents";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
const event = {
  id: 4, title: "Partner workshop", starts_at: "2027-11-01T10:00:00Z", ends_at: "2027-11-01T12:00:00Z",
  host_name: "Host", host_slug: "host", registration_open: true, registration_requires_approval: false,
  registration_audience: "participating_organizations", host_waiver: null, custom_form: null, series: null,
  ticket_selection_required: false, ticket_types: [], promo_codes_enabled: false,
};

it("invalidates the payments tab when a partner registration succeeds", async () => {
  request.mockImplementation((_path, init) => Promise.resolve(init?.method === "POST"
    ? { registration_id: 8, status: "registered", amount_due: "100.00" } : [event]));
  const client = new QueryClient();
  const key = ["member", "partner", "payments"];
  client.setQueryData(key, []);
  render(<QueryClientProvider client={client}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /Register/ }));
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
});

it.each([["Pacific/Kiritimati", "January 16, 2027"], ["Pacific/Pago_Pago", "January 15, 2027"]])(
  "shows the partner event's own day in %s (screens-01a-r3 L1)", async (timezone_name, day) => {
    request.mockResolvedValue([{ ...event, starts_at: "2027-01-15T11:00:00Z", ends_at: "2027-01-15T13:00:00Z", timezone_name }]);
    render(<QueryClientProvider client={new QueryClient()}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
    expect(await screen.findByLabelText(day)).toBeVisible();
  });

it("says on the partner event's own clock when registration closed while the form was open (screens-01a-r4 F2)", async () => {
  const row = { ...event, promo_codes_enabled: true, effective_registration_cutoff_at: "2026-01-15T11:00:00Z", timezone_name: "Pacific/Kiritimati" };
  request.mockResolvedValue([row]);
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: /Register/ }));
  expect(await screen.findByRole("dialog")).toBeVisible();
  request.mockResolvedValue([{ ...row, registration_open: false }]);
  await client.invalidateQueries();
  expect(await within(screen.getByRole("dialog")).findByText(/^Closed at Jan 16, 2026.*1:00.*GMT\+14/)).toBeVisible();
});

// screens-01a-r5 L1: the line stands in the list, where a member sees it without opening a form.
it.each([
  { state: "open", registration_open: true, cutoff: "2099-01-15T11:00:00Z", line: /^Registration closes at Jan 16, 2099.*1:00.*GMT\+14/ },
  { state: "closed", registration_open: false, cutoff: "2026-01-15T11:00:00Z", line: /^Closed at Jan 16, 2026.*1:00.*GMT\+14/ },
])("names the closing time in the list while registration is $state", async ({ registration_open, cutoff, line }) => {
  request.mockResolvedValue([{ ...event, registration_open, effective_registration_cutoff_at: cutoff, timezone_name: "Pacific/Kiritimati" }]);
  render(<QueryClientProvider client={new QueryClient()}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  expect(await screen.findByText(line)).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it.each([
  { why: "seats are still being filled after it", registration_open: true, cutoff: "2026-01-15T11:00:00Z" },
  { why: "the event closed for another reason", registration_open: false, cutoff: "2099-01-15T11:00:00Z" },
])("leaves the closing time out when $why", async ({ registration_open, cutoff }) => {
  request.mockResolvedValue([{ ...event, registration_open, effective_registration_cutoff_at: cutoff }]);
  render(<QueryClientProvider client={new QueryClient()}><PartnerEvents makerspaceId={2} slug="partner" /></QueryClientProvider>);
  expect(await screen.findByText("Hosted by Host")).toBeVisible();
  expect(screen.queryByText(/clos(es|ed) at/i)).toBeNull();
});
