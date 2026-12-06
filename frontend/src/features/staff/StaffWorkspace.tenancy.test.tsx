import { setRouteSessionContext } from "../../lib/api/sessionContext";
import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { StaffWorkspace } from "./StaffWorkspace";
import { defaults, LocationProbe, queryClient, renderWorkspace, resetShellMocks, user } from "../../../e2e/fixtures/staffShellHarness";
import type { StaffAuthUser } from "../../lib/api";

beforeEach(() => { setRouteSessionContext("person"); resetShellMocks(); });
const location = () => screen.getByTestId("location").textContent;
// UI-TENANCY: a person whose access to the space comes only from an organization grant.
const orgEntry = { id: 1, slug: "lab", role_name: "Acme Collective", role_names: [], source: "organization", actions: ["view_inventory"] };
const orgProps = { actions: ["view_inventory"], user: user({ makerspaces: [orgEntry] as unknown as StaffAuthUser["makerspaces"] }) };

describe("StaffWorkspace tenancy (UI-TENANCY)", () => {
  it("P1-1 an organization-derived staffer lands on their work, not the membership-only dashboard", () => {
    renderWorkspace("/m/lab/admin", orgProps);
    expect(location()).toBe("/m/lab/admin/inventory");
    expect(screen.queryByRole("link", { name: "Home" })).toBeNull();
  });
  it("P1-1 a local member with the same action keeps the dashboard", () => {
    renderWorkspace("/m/lab/admin", { actions: ["view_inventory"] });
    expect(location()).toBe("/m/lab/admin/dashboard");
  });
  it("P1-1 a dashboard URL redirects an organization-derived staffer and says why", () => {
    renderWorkspace("/m/lab/admin/dashboard", orgProps);
    expect(location()).toBe("/m/lab/admin/inventory");
    expect(screen.getByText(/comes through an organization/)).toBeInTheDocument();
  });
  it("P2-1 the workspace names organization access, not a role called after the organization", () => {
    renderWorkspace("/m/lab/admin/inventory", orgProps);
    expect(screen.getAllByText(/Acme Collective \(organization access\)/).length).toBeGreaterThan(0);
  });
  it("P2-2 a space switch onto a page the new space does not open lands home and explains it", () => {
    const props = { ...defaults(), actions: ["view_inventory"] };
    render(<MemoryRouter initialEntries={[{ pathname: "/m/lab/admin/settings", state: { spaceSwitch: true } }]}>
      <QueryClientProvider client={queryClient()}><StaffWorkspace {...props} /><LocationProbe /></QueryClientProvider></MemoryRouter>);
    expect(location()).toBe("/m/lab/admin/dashboard");
    expect(screen.getByText(/isn.t open to you in Community Lab/)).toBeInTheDocument();
    expect(screen.queryByText("Access denied")).toBeNull();
  });
  it("P2-2 a typed URL to a denied page still shows the denial (W12 unchanged)", () => {
    renderWorkspace("/m/lab/admin/settings", { actions: ["view_inventory"] });
    expect(location()).toBe("/m/lab/admin/settings");
    expect(screen.getByText("Access denied")).toBeInTheDocument();
  });
  it("P2-3 the switcher marks the open space and shows the role", () => {
    renderWorkspace();
    fireEvent.click(screen.getAllByRole("button", { name: /Community Lab.*Space Manager/ })[0]);
    expect(screen.getByRole("button", { name: "Community Lab · Space Manager (current)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "B" })).toBeInTheDocument();
  });
  it("P2-4 P2-5 the superadmin's space warning stays off platform pages, which say they cover every space", () => {
    renderWorkspace("/admin/platform-dashboard", { isSuperadmin: true });
    expect(screen.queryByText(/as the platform superadmin/)).toBeNull();
    expect(screen.getAllByText(/platform page, all spaces/).length).toBeGreaterThan(0);
  });
  it("P2-4 the superadmin's space warning still shows on the space's own pages", () => {
    renderWorkspace("/admin/inventory", { isSuperadmin: true });
    expect(screen.getByText("Working in Community Lab as the platform superadmin.")).toBeInTheDocument();
  });
  it("P3-2 the superadmin's space page URL names the chosen space", () => {
    renderWorkspace("/admin/inventory", { isSuperadmin: true });
    expect(location()).toBe("/admin/inventory?for_space=lab");
  });
  it("P3-2 a platform page carries no space, and an existing space hint is left for the hint hook", () => {
    renderWorkspace("/admin/platform-dashboard", { isSuperadmin: true });
    expect(location()).toBe("/admin/platform-dashboard");
  });
  it("P3-2 a shared link's own space is never overwritten by the stored selection", () => {
    renderWorkspace("/admin/inventory?for_space=b", { isSuperadmin: true });
    expect(location()).toBe("/admin/inventory?for_space=b");
  });
  it("P3-3 a link to a space the person does not staff says so, without naming that space", () => {
    renderWorkspace("/m/ghost/admin/inventory");
    expect(location()).toBe("/m/lab/admin/inventory");
    expect(screen.getByText("You don't have access to that space; showing Community Lab.")).toBeInTheDocument();
    expect(screen.queryByText(/ghost/)).toBeNull();
  });
  it("P3-3 the person's own space shows no access notice", () => {
    renderWorkspace("/m/lab/admin/inventory");
    expect(screen.queryByText(/don't have access to that space/)).toBeNull();
  });
});
