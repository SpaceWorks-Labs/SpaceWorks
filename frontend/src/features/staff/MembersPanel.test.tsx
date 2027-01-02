import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MembersPanel } from "./MembersPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const roster = {
  count: 1,
  next: null,
  previous: null,
  results: [{
    id: 7,
    status: "active",
    user: { id: 9, username: "walkin", email: "", display_name: "Walk In" },
    assigned_role: { id: 1, name: "Member", slug: "member" },
    role_ids: [1],
    roles: [{ id: 1, name: "Member", slug: "member" }],
    can_refer: false,
    can_verify: false,
    verified_at: null,
    activated_at: null,
    revoked_at: null,
    revocation_reason: "",
    waiver_accepted_at: null,
    waiver_version_accepted: null,
    waiver_current: false,
    waiver_required: true,
    payment: null,
  }],
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter><QueryClientProvider client={client}>
      <MembersPanel makerspaceId={3} membershipEnabled={false} actorActions={["manage_makerspace"]} isSuperadmin onAuthRefresh={() => {}} />
    </QueryClientProvider></MemoryRouter>,
  );
}

describe("MembersPanel waiver controls", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation((url: string) => {
      if (url.startsWith("/admin/memberships?")) return Promise.resolve(roster);
      if (url.includes("presence-sessions")) return Promise.resolve([]);
      if (url.endsWith("/roles")) return Promise.resolve([{ id: 1, name: "Member", slug: "member", granted_actions: [] }]);
      return Promise.resolve({});
    });
  });

  it("keeps core waiver controls available when community membership is disabled", async () => {
    renderPanel();

    expect(await screen.findByText("Record witnessed acceptance")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Waivers" }));
    expect(await screen.findByText("Publish waiver")).toBeInTheDocument();
    expect(screen.queryByText("Can refer")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /^Members/ }));

    fireEvent.click(screen.getByText("Record witnessed acceptance"));
    fireEvent.click(screen.getByRole("button", { name: "I saw them accept" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/memberships/7/waiver/witness",
      { method: "POST", body: JSON.stringify({}) },
    ));
  });
});

const pendingRequests = {
  count: 2,
  next: null,
  previous: null,
  results: [
    { id: 41, kind: "request", state: "requested", invite_email: "joiner@example.test", user: { id: 5, username: "joiner" }, assigned_role: null, decision_note: "", created_at: "2026-10-01T00:00:00Z", decided_at: null },
    { id: 42, kind: "invite", state: "invited", invite_email: "staff@example.test", user: null, assigned_role: { id: 2, name: "Inventory Manager", slug: "inventory_manager", granted_actions: ["view_inventory"] }, decision_note: "", created_at: "2026-10-01T00:00:00Z", decided_at: null },
  ],
};

function renderWith(membershipEnabled: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { client, ...render(
    <MemoryRouter><QueryClientProvider client={client}>
      <MembersPanel makerspaceId={3} membershipEnabled={membershipEnabled} actorActions={["manage_makerspace"]} isSuperadmin onAuthRefresh={() => {}} />
    </QueryClientProvider></MemoryRouter>,
  ) };
}

describe("MembersPanel request queue", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation((url: string) => {
      if (url.startsWith("/admin/memberships?")) return Promise.resolve(roster);
      if (url.startsWith("/admin/membership-requests?")) return Promise.resolve(pendingRequests);
      if (url.includes("invitation-requests") || url.includes("membership-plans")) return Promise.resolve([]);
      if (url.includes("presence-sessions")) return Promise.resolve([]);
      if (url.endsWith("/roles")) return Promise.resolve([{ id: 1, name: "Member", slug: "member", granted_actions: [] }, { id: 2, name: "Inventory Manager", slug: "inventory_manager", granted_actions: ["view_inventory"] }]);
      return Promise.resolve({});
    });
  });

  it("approves as Member even when staff roles are listed first", async () => {
    const fallback = staffRequest.getMockImplementation()!;
    staffRequest.mockImplementation((url: string, init?: RequestInit) => url.endsWith("/roles")
      ? Promise.resolve([{ id: 2, name: "Inventory Manager", slug: "inventory_manager", granted_actions: ["view_inventory"] },
        { id: 1, name: "Member", slug: "member", granted_actions: [] }]) : fallback(url, init));
    renderWith(true);
    fireEvent.click(await screen.findByRole("tab", { name: /^Requests/ }));

    fireEvent.click(await screen.findByText("Approve"));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/membership-requests/41/approve",
      { method: "POST", body: JSON.stringify({ role_id: 1 }) },
    ));
  });

  it("invites with the shown role, and posts a changed one", async () => {
    renderWith(true);
    fireEvent.click(screen.getByRole("button", { name: "Invite member" }));
    fireEvent.change(await screen.findByLabelText("Invite email"), { target: { value: "new@example.test" } });
    fireEvent.click(screen.getByText("Invite"));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspace/3/membership-invitations",
      { method: "POST", body: JSON.stringify({ invite_email: "new@example.test", role_id: 1 }) },
    ));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Invite member" }));
    fireEvent.change(screen.getByLabelText("Invite role"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("Invite email"), { target: { value: "other@example.test" } });
    fireEvent.click(screen.getByText("Invite"));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspace/3/membership-invitations",
      { method: "POST", body: JSON.stringify({ invite_email: "other@example.test", role_id: 2 }) },
    ));
  });

  it("lists invitations with the module off and lets staff cancel one", async () => {
    renderWith(false);
    fireEvent.click(await screen.findByRole("tab", { name: /^Invitations/ }));

    fireEvent.click(await screen.findByText("Cancel invitation"));
    fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "Invitation no longer needed" } });
    fireEvent.click(screen.getByText("Confirm decision"));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/membership-requests/42/revoke",
      { method: "POST", body: JSON.stringify({ reason: "Invitation no longer needed" }) },
    ));
  });

  it("sends an optional plan with approval", async () => {
    staffRequest.mockImplementation((url: string) => {
      if (url.startsWith("/admin/memberships?")) return Promise.resolve(roster);
      if (url.startsWith("/admin/membership-requests?")) return Promise.resolve(pendingRequests);
      if (url.includes("membership-plans")) return Promise.resolve([{ id: 8, name: "Monthly", amount: "5", currency: "usd", is_active: true }]);
      if (url.endsWith("/roles")) return Promise.resolve([{ id: 1, name: "Member", slug: "member", granted_actions: [] }]);
      return Promise.resolve([]);
    });
    renderWith(true);
    fireEvent.click(await screen.findByRole("tab", { name: /^Requests/ }));
    await within(screen.getByLabelText("Approval plan (optional)")).findByRole("option", { name: /Monthly/ });
    fireEvent.change(screen.getByLabelText("Approval plan (optional)"), { target: { value: "8" } });
    fireEvent.click(await screen.findByText("Approve"));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/membership-requests/41/approve", { method: "POST", body: JSON.stringify({ role_id: 1, plan_id: 8 }) }));
  });

  it("posts decline and revoke reasons only after confirmation and refreshes affected views", async () => {
    const { client } = renderWith(true);
    const invalidate = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(await screen.findByRole("tab", { name: /^Requests/ }));
    fireEvent.click(await screen.findByText("Decline"));
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/membership-requests/41/revoke", expect.anything());
    fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "Full" } });
    fireEvent.click(screen.getByText("Confirm decision"));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/membership-requests/41/revoke", { method: "POST", body: JSON.stringify({ reason: "Full" }) }));
    await waitFor(() => expect(screen.queryByLabelText("Decision reason")).toBeNull());
    fireEvent.click(screen.getByRole("tab", { name: /^Members/ }));
    fireEvent.click(screen.getByRole("button", { name: "Actions for Walk In" }));
    invalidate.mockClear();
    fireEvent.click(screen.getByRole("menuitem", { name: "Revoke" }));
    fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "Moved away" } });
    fireEvent.click(screen.getByText("Confirm decision"));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/memberships/7/revoke", { method: "POST", body: JSON.stringify({ reason: "Moved away" }) }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["presence", "staff", 3, "roster"] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 3] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member-cards", 3] });
  });

  it("fetches both second pages without reusing page-one rows", async () => {
    staffRequest.mockImplementation((url: string) => {
      if (url.startsWith("/admin/memberships?")) return Promise.resolve(url.includes("page=2") ? { count: 25, next: null, previous: "previous", results: [{ ...roster.results[0], id: 70, user: { ...roster.results[0].user, id: 90, display_name: "Second Page" } }] } : { ...roster, count: 25, next: "next" });
      if (url.startsWith("/admin/membership-requests?")) return Promise.resolve(url.includes("page=2") ? { count: 25, next: null, previous: "previous", results: [{ ...pendingRequests.results[0], id: 410, user: { id: 50, username: "second-joiner" } }] } : { ...pendingRequests, count: 25, next: "next" });
      if (url.endsWith("/roles")) return Promise.resolve([{ id: 1, name: "Member", slug: "member", granted_actions: [] }]);
      return Promise.resolve([]);
    });
    renderWith(false);
    await screen.findByText("Walk In");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Second Page")).toBeVisible();
    expect(screen.queryByText("Walk In")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: /^Invitations/ }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("second-joiner")).toBeVisible();
    expect(screen.queryByText("joiner")).toBeNull();
    expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("/admin/memberships?makerspace_id=3&page=2"));
    expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("/admin/membership-requests?makerspace_id=3&page=2"));
  });

  it("keeps request filters and sort in server state without resetting the roster page", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/admin/members?page=2&requestPage=3"]}><QueryClientProvider client={client}>
      <MembersPanel makerspaceId={3} membershipEnabled={false} actorActions={["manage_makerspace"]} isSuperadmin onAuthRefresh={() => {}} />
    </QueryClientProvider></MemoryRouter>);
    fireEvent.click(await screen.findByRole("tab", { name: /^Invitations/ }));
    // DEEP-UX-3: the state filter is a radiogroup of named stages.
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Request state" })).getByRole("radio", { name: "Invited" }));
    fireEvent.change(await screen.findByLabelText("Request sort"), { target: { value: "created_at" } });
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/membership-requests?makerspace_id=3&page=1&state=invited&ordering=created_at"));
    expect(staffRequest.mock.calls.filter(([url]) => url.startsWith("/admin/memberships?"))
      .every(([url]) => url.includes("page=2"))).toBe(true);
  });

  it("reveals a selected palette result and can clear its URL filter", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/admin/members?id=7"]}><QueryClientProvider client={client}>
      <MembersPanel makerspaceId={3} membershipEnabled={false} actorActions={["manage_makerspace"]} isSuperadmin onAuthRefresh={() => {}} />
    </QueryClientProvider></MemoryRouter>);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("&id=7")));
    fireEvent.click(await screen.findByRole("button", { name: "Remove selected result" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringMatching(/\/admin\/memberships\?.*&id=$/)));
    expect(screen.queryByRole("button", { name: "Remove selected result" })).toBeNull();
  });
});
