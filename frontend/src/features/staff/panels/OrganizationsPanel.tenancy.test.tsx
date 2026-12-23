import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OrganizationsPanel } from "./OrganizationsPanel";

const { api, useOrganizations, useOrganization, reset } = vi.hoisted(() => ({ api: { deleteOrganization: undefined as undefined | ((id: number, done?: () => void) => unknown) }, useOrganizations: vi.fn(), useOrganization: vi.fn(), reset: vi.fn() }));
vi.mock("../organizationsApi", () => ({ useOrganizations, useOrganization }));
vi.mock("../../organizations/organizationSelfServiceApi", () => ({
  useDeleteOrganization: (id: number, done?: () => void) => api.deleteOrganization?.(id, done) ?? ({ error: null, isPending: false, mutate: vi.fn(), reset }),
  useOrganizationCreationPolicy: () => ({ isError: false, isLoading: false, data: undefined }),
}));
vi.mock("../OrganizationProfileForm", () => ({ OrganizationProfileForm: () => <p>Profile fields</p> }));
vi.mock("../../../lib/tenant", () => ({ useTenant: () => ({ mode: "central" }) }));
vi.mock("../../organizations/OrganizationSelfCreation", () => ({ useOrganizationSelfCreationVisible: () => false, OrganizationSelfCreation: () => null }));
vi.mock("../OrganizationSetup", () => ({ OrganizationCreate: () => null, OrganizationLinks: () => null }));

describe("organizations panel tenancy (UI-TENANCY P3-1)", () => {
  beforeEach(() => {
    reset.mockClear();
    window.history.replaceState(null, "", "/admin/organizations");
    useOrganizations.mockReturnValue({ isLoading: false, isError: false, data: { count: 2, results: [{ id: 1, name: "North", slug: "north" }, { id: 2, name: "South", slug: "south" }] } });
    useOrganization.mockImplementation((id: number | null) => ({ isLoading: false, isError: false, data: id ? { id, name: "North", slug: "north", governance_actions: [], public_profile_enabled: false } : undefined }));
  });
  it("leaves the only organization before the list refreshes, and stays out (screens-02a F14)", async () => {
    let rows = [{ id: 1, name: "North", slug: "north" }];
    useOrganizations.mockImplementation(() => ({ isLoading: false, isError: false, data: { count: rows.length, results: rows } }));
    useOrganization.mockImplementation((id: number | null) => ({ isLoading: false, isError: false, data: id ? { id, name: "North", slug: "north", governance_actions: ["delete_organization"], public_profile_enabled: false } : undefined }));
    // The real hook drops the row, then calls `done`, then refreshes.
    const mutate = vi.fn(); let done: undefined | (() => void);
    api.deleteOrganization = (_id, onDeleted) => { done = onDeleted; return { error: null, isPending: false, mutate, reset }; };
    try {
      render(<QueryClientProvider client={new QueryClient()}><OrganizationsPanel /></QueryClientProvider>);
      await waitFor(() => expect(useOrganization).toHaveBeenLastCalledWith(1));
      rows = [];
      act(() => done?.());
      expect(done).toBeTypeOf("function");
      expect(new URLSearchParams(window.location.search).get("org")).toBeNull();
      expect(useOrganization).toHaveBeenLastCalledWith(null);
    } finally { api.deleteOrganization = undefined; }
  });

  it("offers the way back when the one organization cannot be opened", async () => {
    useOrganizations.mockReturnValue({ isLoading: false, isError: false, data: { count: 1, results: [{ id: 1, name: "North", slug: "north" }] } });
    useOrganization.mockReturnValue({ isLoading: false, isError: true, error: new Error("Gone"), data: undefined, refetch: vi.fn() });
    window.history.replaceState(null, "", "/admin/organizations?org=9");
    render(<QueryClientProvider client={new QueryClient()}><OrganizationsPanel /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: /More/ }));
    expect(await screen.findByRole("menuitem", { name: /All organizations/ })).toBeVisible();
  });
  it("clears the previous organization's delete outcome when another organization is opened", () => {
    render(<QueryClientProvider client={new QueryClient()}><OrganizationsPanel /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: /South/ }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(new URLSearchParams(window.location.search).get("org")).toBe("2");
  });
});
