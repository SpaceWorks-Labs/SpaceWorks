import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { OrganizationHoursBankBalance } from "./OrganizationHoursBankBalance";
import { OrganizationHoursBankEditor } from "./OrganizationHoursBankEditor";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));

const bank = { organization_id: 5, makerspace_id: 2, configured: true, allowance_minutes: 600, period: "monthly",
  period_key: "2030-01", period_ends_at: "2030-02-01T00:00:00+00:00", pool_minutes: 600, used_minutes: 120, remaining_minutes: 480 };
const row = { id: 1, entry: "consume", minutes: -120, period_key: "2030-01", booking_id: 9, reason: "", actor_name: "Ada",
  created_at: "2030-01-02T10:00:00Z" };
const page = { count: 1, next: null, previous: null, results: [row] };

const wrap = (node: React.ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

beforeEach(() => {
  mock.request.mockReset();
  mock.request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "PATCH") return bank;
    if (init?.method === "POST") return { ...row, id: 2, entry: "grant", minutes: 60, reason: "Sponsorship" };
    if (path.includes("/ledger/")) return page;
    if (path === "/admin/organizations/5/hours-bank/") return { banks: [{ ...bank, makerspace_name: "Alpha Lab" }] };
    return bank;
  });
});

it("shows the balance and ledger and saves the allowance in minutes", async () => {
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  expect(await screen.findByText(/8 h left of 10 h/)).toBeInTheDocument();
  expect(await screen.findByText(/booking 9/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Allowance (hours per period)"), { target: { value: "12.5" } });
  fireEvent.change(screen.getByLabelText("Resets"), { target: { value: "yearly" } });
  fireEvent.click(screen.getByRole("button", { name: "Save allowance" }));
  await waitFor(() => expect(mock.request).toHaveBeenCalledWith("/admin/makerspace/2/organizations/5/hours-bank/", {
    method: "PATCH", body: JSON.stringify({ allowance_minutes: 750, period: "yearly" }) }));
});

it("needs a reason before a grant and sends a positive adjustment as a grant", async () => {
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  const add = await screen.findByRole("button", { name: "Add to ledger" });
  fireEvent.change(screen.getByLabelText("Grant or adjust (hours, negative to remove)"), { target: { value: "1" } });
  expect(add).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Sponsorship" } });
  fireEvent.click(add);
  await waitFor(() => expect(mock.request).toHaveBeenCalledWith("/admin/makerspace/2/organizations/5/hours-bank/ledger/", {
    method: "POST", body: JSON.stringify({ entry: "grant", minutes: 60, reason: "Sponsorship" }) }));
});

it("shows the hours to staff limited to one unit and lets them change nothing", async () => {
  const answer = mock.request.getMockImplementation()!;
  mock.request.mockImplementation(async (path: string, init?: { method?: string }) =>
    path.includes("/member-units") ? { units: [], scoped: true } : answer(path, init));
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  expect(await screen.findByText("Your role is limited to one unit, so you can't change this.")).toBeVisible();
  expect(screen.getByText(/8 h left of 10 h/)).toBeVisible();
  expect(await screen.findByText(/booking 9/)).toBeVisible();
  for (const field of ["Allowance (hours per period)", "Resets", "Grant or adjust (hours, negative to remove)", "Reason"])
    expect(screen.getByLabelText(field)).toBeDisabled();
  for (const name of ["Save allowance", "Add to ledger"]) expect(screen.getByRole("button", { name })).toBeDisabled();
});

it("tells staff when no allowance exists and hides the adjust form", async () => {
  mock.request.mockImplementation(async (path: string) => path.includes("/ledger/") ? { ...page, results: [] }
    : { ...bank, configured: false, allowance_minutes: 0, pool_minutes: 0, remaining_minutes: 0, period: "none", period_ends_at: null });
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  expect(await screen.findByText(/No allowance set yet/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Add to ledger" })).not.toBeInTheDocument();
});

it("gives an organization admin a read-only balance without actor names", async () => {
  wrap(<OrganizationHoursBankBalance organizationId={5} />);
  expect(await screen.findByText("Alpha Lab")).toBeInTheDocument();
  expect(screen.getByText(/8 h left of 10 h/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Save allowance" })).not.toBeInTheDocument();
});

it("explains an allowance refused below the held hours, in plain words (decision 1136)", async () => {
  const { StructuredApiError } = await import("../../lib/api/errors");
  mock.request.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method === "PATCH") throw new StructuredApiError(409, { code: "organization_hours_below_held", detail: "raw", held_minutes: 150, minimum_allowance_minutes: 150 });
    if (path.includes("/ledger/")) return page;
    return bank;
  });
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  fireEvent.change(await screen.findByLabelText("Allowance (hours per period)"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Save allowance" }));
  expect(await screen.findByText(/2\.5 h are already booked this period, so the allowance can't go below 2\.5 h/)).toBeInTheDocument();
});

it("explains a period change refused while grants exist (decision 1136)", async () => {
  const { organizationHoursRefusalText } = await import("./organizationHoursRefusals");
  const { StructuredApiError } = await import("../../lib/api/errors");
  expect(organizationHoursRefusalText(new StructuredApiError(409, { code: "organization_hours_period_has_grants", detail: "raw" })))
    .toMatch(/reset period can't change yet/);
});

it("keeps an unsaved allowance while granting hours refetches the bank (screens-01b F23)", async () => {
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  const allowance = await screen.findByLabelText("Allowance (hours per period)");
  fireEvent.change(allowance, { target: { value: "42" } });
  fireEvent.change(screen.getByLabelText("Grant or adjust (hours, negative to remove)"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Sponsorship" } });
  mock.request.mockImplementation(async (path: string, init?: { method?: string }) => init?.method === "POST" ? { ...row, id: 2 }
    : path.includes("/ledger/") ? page : { ...bank, pool_minutes: 660, remaining_minutes: 540 });
  fireEvent.click(screen.getByRole("button", { name: "Add to ledger" }));
  expect(await screen.findByText(/9 h left of 11 h/)).toBeInTheDocument();
  expect(screen.getByLabelText("Allowance (hours per period)")).toHaveValue(42);
});

it("a server fault offers Retry (screens-01b F22)", async () => {
  const { StructuredApiError } = await import("../../lib/api/errors");
  mock.request.mockRejectedValue(new StructuredApiError(500, { detail: "Down" }));
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
});

it("keeps an allowance typed while the previous one is being saved (screens-01b F23)", async () => {
  let answer!: (value: unknown) => void;
  const normal = mock.request.getMockImplementation()!;
  mock.request.mockImplementation((path: string, init?: { method?: string }) => init?.method === "PATCH"
    ? new Promise(resolve => { answer = resolve; }) : normal(path, init));
  wrap(<OrganizationHoursBankEditor makerspaceId={2} organizationId={5} />);
  const allowance = await screen.findByLabelText("Allowance (hours per period)");
  fireEvent.change(allowance, { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Save allowance" }));
  await waitFor(() => expect(answer).toBeDefined());
  fireEvent.change(allowance, { target: { value: "13" } });
  mock.request.mockClear();
  answer({ ...bank, allowance_minutes: 720 });
  await waitFor(() => expect(mock.request).toHaveBeenCalledWith("/admin/makerspace/2/organizations/5/hours-bank/"));
  await waitFor(() => expect(allowance).toHaveValue(13));
});
