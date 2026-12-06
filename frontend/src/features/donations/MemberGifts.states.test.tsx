import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): "You haven't given to this space yet." showed while loading and on a failed read.
const api = vi.hoisted(() => ({ memberGifts: vi.fn(), memberPledges: vi.fn(async () => []), changeMemberPledge: vi.fn() }));
const switches = vi.hoisted(() => ({ recurring: false }));
vi.mock("../members/calendarFeeds/MemberCalendarLinks", () => ({
  useSpaceSwitches: () => Object.assign((key: string) => key === "finance.donations" || (switches.recurring && key === "finance.recurring_donations"), { known: true }) }));
vi.mock("../../lib/tenant", async original => ({ ...(await original<typeof import("../../lib/tenant")>()),
  useTenantPath: () => (path: string) => `/m/lab/${path}` }));
vi.mock("./donationsApi", async original => ({ ...(await original<typeof import("./donationsApi")>()), donationsApi: api }));

import { StructuredApiError } from "../../lib/api";
import { MemberGifts } from "./MemberGifts";
import { donationKeys, type PledgeStatus } from "./donationsApi";

const tree = (client: QueryClient) => <QueryClientProvider client={client}>
  <MemoryRouter><MemberGifts makerspaceId={3} makerspaceSlug="lab" /></MemoryRouter></QueryClientProvider>;
const show = () => render(tree(new QueryClient({ defaultOptions: { queries: { retry: false } } })));

beforeEach(() => { api.memberGifts.mockReset(); api.memberPledges.mockClear(); switches.recurring = false; });

it("shows member pledge controls only while recurring donations are on, even with cached pledges", async () => {
  api.memberGifts.mockResolvedValue([]);
  const pledge: PledgeStatus = { id: 5, makerspace: "Lab", campaign: "", amount: "100.00", currency: "inr", interval: "monthly",
    status: "active", starts_on: "2026-11-01", next_due_on: "2026-12-01", donor_pan_masked: "", manage_token: "tk" };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(donationKeys.memberPledges(3), [pledge]);
  const view = render(tree(client));
  await screen.findByText("You haven't given to this space yet.");
  expect(screen.queryByRole("form", { name: "Change this pledge" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
  expect(api.memberPledges).not.toHaveBeenCalled();

  switches.recurring = true;
  view.rerender(tree(client));
  expect(screen.getByRole("form", { name: "Change this pledge" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Pause" })).toBeVisible();
});

describe("My gifts server states", () => {
  it("shows loading, not the empty sentence", () => {
    api.memberGifts.mockReturnValue(new Promise(() => undefined));
    show();
    expect(screen.getByText("Loading your gifts…")).toBeInTheDocument();
    expect(screen.queryByText("You haven't given to this space yet.")).toBeNull();
  });

  it("explains an outage with Retry and recovers to the empty state", async () => {
    api.memberGifts.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Busy." })).mockResolvedValue([]);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("You haven't given to this space yet.")).toBeVisible();
  });
});
