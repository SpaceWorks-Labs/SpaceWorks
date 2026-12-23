import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { organizationActionLabel } from "./lifecycleLabels";
import { OrganizationInvitations } from "./OrganizationInvitations";
import { OrganizationMemberships } from "./OrganizationMemberships";
import type { OrganizationDetail } from "./organizationsApi";
import { staffRequest } from "../../lib/api";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  staffRequest: vi.fn(async () => ({ count: 0, next: null, previous: null, results: [] })) }));

const organization = { id: 4, slug: "guild", name: "Guild", governance_actions: ["manage_organization_members", "manage_organization_profile"],
  granted_actions: ["manage_events", "view_inventory", "some_future_action"], is_active: true, review_status: "approved" } as unknown as OrganizationDetail;

it("keeps the invitation list available while creation is paused on a suspended organization", async () => {
  render(<QueryClientProvider client={new QueryClient()}><OrganizationInvitations organization={{ ...organization, review_status: "suspended" }} /></QueryClientProvider>);
  expect(await screen.findByText("No invitations yet.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Create invitation" })).toBeNull();
});

it("keeps authority removals available during suspension and hides grants and reactivation", async () => {
  vi.mocked(staffRequest).mockResolvedValueOnce({ count: 1, next: null, results: [{
    id: 2, user_id: 12, display_name: "Sam", username: "sam", email: "sam@example.test", status: "suspended",
    governance_actions: ["manage_organization_profile"], granted_actions: [], created_at: "2026-11-01T00:00:00Z",
  }] });
  render(<QueryClientProvider client={new QueryClient()}><OrganizationMemberships organization={{ ...organization, review_status: "suspended" }} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Manage Sam" }));
  const actions = within(screen.getByRole("menu")).getAllByRole("menuitem");
  expect(actions).toHaveLength(1);
  expect(actions[0]).toHaveAccessibleName("Revoke: Edit the organization profile");
});

describe("OrganizationInvitations action labels (OR-5)", () => {
  it("words each governance and makerspace action instead of showing its code", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OrganizationInvitations organization={organization} /></QueryClientProvider>);
    expect(await screen.findByRole("checkbox", { name: "Manage organization members" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Edit the organization profile" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Manage events" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "View inventory" })).toBeInTheDocument();
    expect(screen.queryByText(/manage_|view_inventory/)).toBeNull();
  });

  it("falls back to readable words for an action added later", () => {
    expect(organizationActionLabel("some_future_action")).not.toContain("_");
  });

  it("creates one invitation for a repeated submit and keeps its link selectable if copying fails", async () => {
    const original = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    Object.defineProperty(navigator, "clipboard", {
      configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("Blocked")) },
    });
    vi.mocked(staffRequest).mockClear().mockImplementation(async (_path, options) => options?.method === "POST"
      ? { token: "raw-invitation-once" } : { count: 0, next: null, previous: null, results: [] });
    try {
      render(<QueryClientProvider client={new QueryClient()}><OrganizationInvitations organization={organization} /></QueryClientProvider>);
      const form = screen.getByRole("button", { name: "Create invitation" }).closest("form")!;
      act(() => { fireEvent.submit(form); fireEvent.submit(form); });
      const link = await screen.findByRole("textbox", { name: "Invitation link" });
      expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1);
      fireEvent.click(screen.getByRole("button", { name: "Copy link" }));

      expect(await screen.findByText(/^Couldn't copy the link\./)).toBeVisible();
      expect(link).toHaveValue(`${window.location.origin}/organization-invitations/redeem/raw-invitation-once`);
    } finally {
      if (original) Object.defineProperty(navigator, "clipboard", original);
      else Reflect.deleteProperty(navigator, "clipboard");
    }
  });
});

it("asks before handing out organization authority, naming the person (screens-01b F14)", async () => {
  vi.mocked(staffRequest).mockClear();
  vi.mocked(staffRequest).mockResolvedValueOnce({ count: 1, next: null, results: [{
    id: 2, user_id: 12, display_name: "Sam", username: "sam", email: "sam@example.test", status: "active",
    governance_actions: [], granted_actions: ["manage_events"], created_at: "2026-11-01T00:00:00Z",
  }] });
  render(<QueryClientProvider client={new QueryClient()}><OrganizationMemberships organization={organization} /></QueryClientProvider>);
  expect(await screen.findByText(/Makerspace actions: Manage events/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Manage Sam" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Grant: Manage organization members" }));
  expect(screen.getByRole("dialog", { name: "Give this to Sam?" })).toBeVisible();
  expect(vi.mocked(staffRequest).mock.calls.some(([, init]) => init?.method)).toBe(false);
});
