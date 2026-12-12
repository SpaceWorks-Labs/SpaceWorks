import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "../areaOverview/allowedTabsContext";
import { MemberActivitySection } from "./MemberActivitySection";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

describe("member 360 membership and profile area (decision 977)", () => {
  beforeEach(() => { api.staffRequest.mockReset(); });

  it("shows the same set the member sees, with links into the desks that hold the rows", async () => {
    api.staffRequest.mockResolvedValue({ member_id: 21, errors: [], areas: [
      { area: "membership", count: 6, rows_visible: true, plan: "Standard", paused: true, card: true, groupings: 2, certifications: 1, quizzes_passed: 1,
        lost_found_claims: 1, projects: 3,
        rows: [{ id: 8, label: "Green cap", status: "claim_pending", at: null, link: { tab: "members", filters: { section: "lostfound" } } }] },
    ] });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/m/lab/admin/members"]}><AllowedTabsContext.Provider value={["members"]}>
        <MemberActivitySection makerspaceId={4} userId={21} /></AllowedTabsContext.Provider></MemoryRouter></QueryClientProvider>);
    const block = (await screen.findByRole("heading", { name: /Membership and profile/ })).closest("li")!;
    for (const fact of ["Plan: Standard", "Membership paused", "ID card issued", "2 groupings", "1 certifications", "1 tests passed", "1 lost-and-found claims", "3 published projects"]) {
      expect(within(block).getByText(new RegExp(fact))).toBeVisible();
    }
    expect(within(block).getByRole("link", { name: /Green cap/ })).toHaveAttribute("href", "/m/lab/admin/members?section=lostfound");
  });
});
