import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within, fireEvent } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { OrganizationLinks } from "./OrganizationSetup";

const state = vi.hoisted(() => ({ links: { data: { results: [] as object[] } }, change: {} as object }));
vi.mock("./organizationsApi", () => ({
  useChangeOrganizationLink: () => state.change, useOrganizationLinks: () => state.links,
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

it("shows a refused link change inside its own dialog (screens-01b F21)", () => {
  state.links = { data: { results: [{ id: 1, makerspace: 3, makerspace_name: "Lab", relationship: "affiliate" }] } };
  state.change = { error: new Error("The last governor must stay."), mutate: vi.fn(), reset: vi.fn() };
  render(<QueryClientProvider client={new QueryClient()}><OrganizationLinks id={7} makerspaces={[]} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: /actions/i }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Unlink" }));
  expect(within(screen.getByRole("dialog", { name: "Unlink makerspace?" })).getByRole("alert")).toHaveTextContent("The last governor must stay.");
});
