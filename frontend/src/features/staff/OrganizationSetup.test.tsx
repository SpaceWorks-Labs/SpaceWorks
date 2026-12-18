import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { OrganizationLinks } from "./OrganizationSetup";

vi.mock("./organizationsApi", () => ({
  useChangeOrganizationLink: () => ({}), useOrganizationLinks: () => ({ data: { results: [] } }),
  useCreateOrganization: () => ({}),
}));

it("translates relationship labels while keeping the request values stable", () => {
  const restore = activatePseudoLocale(["Affiliate", "Manager", "Owner"]);
  try {
    render(<QueryClientProvider client={new QueryClient()}><OrganizationLinks id={7} makerspaces={[]} /></QueryClientProvider>);
    const relationship = within(screen.getByRole("combobox", { name: "Relationship" }));
    expect(relationship.getByRole("option", { name: pseudo("Affiliate") })).toHaveValue("affiliate");
    expect(relationship.getByRole("option", { name: pseudo("Manager") })).toHaveValue("manager");
    expect(relationship.getByRole("option", { name: pseudo("Owner") })).toHaveValue("owner");
  } finally { restore(); }
});
