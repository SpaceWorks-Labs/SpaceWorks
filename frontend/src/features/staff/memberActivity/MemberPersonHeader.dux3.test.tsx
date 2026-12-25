import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AllowedTabsContext } from "../areaOverview/allowedTabsContext";
import { MemberActivitySection } from "./MemberActivitySection";
import { areaTarget } from "./memberActivityApi";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function wrap(node: ReactNode, tabs: string[]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/members"]}><AllowedTabsContext.Provider value={tabs}>{node}</AllowedTabsContext.Provider></MemoryRouter>
  </QueryClientProvider>);
}

const base = { member_id: 21, errors: [], areas: [], access_status: "restricted", is_member: true };

describe("member 360 names its person (DEEP-UX-3)", () => {
  beforeEach(() => { api.staffRequest.mockReset(); });

  it("shows identity, membership, the restriction reason and links to the roster row and history", async () => {
    api.staffRequest.mockResolvedValue({ ...base, person: { display_name: "Dana Maker", username: "dana", email: "dana@example.test",
      restriction_reason: "Lost a drill", membership: { id: 9, status: "active", joined_at: "2026-01-02T10:00:00Z", verified: true,
        member_number: 42, roles: ["Member"] } } });
    wrap(<MemberActivitySection makerspaceId={4} userId={21} />, ["members", "audit"]);
    expect(await screen.findByRole("heading", { name: "Dana Maker" })).toBeInTheDocument();
    expect(screen.getByText(/@dana · dana@example.test · Member no. 42/)).toBeInTheDocument();
    expect(screen.getByText("Active member")).toBeInTheDocument();
    expect(screen.getByText("Reason: Lost a drill")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in member roster" })).toHaveAttribute("href", "/m/lab/admin/members?id=9");
    // persona-fx-setup F6: the audit log filtered on the membership row missed the term charge and price changes.
    expect(screen.queryByRole("link", { name: "Audit trail" })).toBeNull();
    api.staffRequest.mockResolvedValue({ count: 2, results: [
      { id: 1, action: "a", action_label: "Membership fee charged", created_at: "2026-03-01T10:00:00Z", actor_display: "Asha", member_user_id: 21, member_id: 9, target_link: null },
      { id: 2, action: "b", action_label: "Fee changed", created_at: "2026-02-01T10:00:00Z", actor_display: "Ravi", member_user_id: 21, member_id: 9, target_link: null }] });
    fireEvent.click(screen.getByRole("button", { name: "Show history" }));
    expect(await screen.findByText("Membership fee charged")).toBeVisible();
    expect(screen.getByText("Fee changed")).toBeVisible();
    const feed = String(api.staffRequest.mock.calls.at(-1)?.[0]);
    expect(feed).toContain("/admin/makerspace/4/activity?");
    expect(new URLSearchParams(feed.split("?")[1]).get("member")).toBe("9");
    expect(screen.queryByRole("combobox", { name: "About member" })).toBeNull();
  });

  it("keeps the audit trail link for a person who is no member", async () => {
    api.staffRequest.mockResolvedValue({ ...base, is_member: false, person: { display_name: "Walk In", username: "walkin" } });
    wrap(<MemberActivitySection makerspaceId={4} userId={21} />, ["audit"]);
    expect((await screen.findByRole("link", { name: "Audit trail" })).getAttribute("href")).toContain("targetId=21");
    expect(screen.queryByRole("button", { name: "Show history" })).toBeNull();
  });

  it("hides roster and audit links the viewer cannot open, and the header where the host names the person", async () => {
    api.staffRequest.mockResolvedValue({ ...base, person: { display_name: "Dana Maker", username: "dana",
      membership: { id: 9, status: "active", joined_at: null, verified: false } } });
    const view = wrap(<MemberActivitySection makerspaceId={4} userId={21} />, []);
    expect(await screen.findByRole("heading", { name: "Dana Maker" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open in member roster" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Audit trail" })).toBeNull();
    view.unmount();
    wrap(<MemberActivitySection makerspaceId={4} userId={21} showPerson={false} />, []);
    expect(await screen.findByText(/Restricted: cannot borrow/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Dana Maker" })).toBeNull();
  });

  it("sends the Payments link to this person's charges", () => {
    expect(areaTarget("money", 21)).toEqual({ tab: "payments", query: { payer: 21 } });
  });
});
