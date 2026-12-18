import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OrganizationsPanel } from "./OrganizationsPanel";

const { useOrganizations, useOrganization, reset } = vi.hoisted(() => ({ useOrganizations: vi.fn(), useOrganization: vi.fn(), reset: vi.fn() }));
vi.mock("../organizationsApi", () => ({ useOrganizations, useOrganization }));
vi.mock("../../organizations/organizationSelfServiceApi", () => ({
  useDeleteOrganization: () => ({ error: null, isPending: false, mutate: vi.fn(), reset }),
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
  it("clears the previous organization's delete outcome when another organization is opened", () => {
    render(<QueryClientProvider client={new QueryClient()}><OrganizationsPanel /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: /South/ }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(new URLSearchParams(window.location.search).get("org")).toBe("2");
  });
});
