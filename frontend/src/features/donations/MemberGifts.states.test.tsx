import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): "You haven't given to this space yet." showed while loading and on a failed read.
const api = vi.hoisted(() => ({ memberGifts: vi.fn(), memberPledges: vi.fn(async () => []), changeMemberPledge: vi.fn() }));
vi.mock("../members/calendarFeeds/MemberCalendarLinks", () => ({
  useSpaceSwitches: () => Object.assign((key: string) => ["finance.donations"].includes(key), { known: true }) }));
vi.mock("../../lib/tenant", async original => ({ ...(await original<typeof import("../../lib/tenant")>()),
  useTenantPath: () => (path: string) => `/m/lab/${path}` }));
vi.mock("./donationsApi", async original => ({ ...(await original<typeof import("./donationsApi")>()), donationsApi: api }));

import { StructuredApiError } from "../../lib/api";
import { MemberGifts } from "./MemberGifts";

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><MemberGifts makerspaceId={3} makerspaceSlug="lab" /></MemoryRouter></QueryClientProvider>);

describe("My gifts server states", () => {
  beforeEach(() => { api.memberGifts.mockReset(); });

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
