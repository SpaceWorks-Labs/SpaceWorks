// unit-scope-wider-4 F4 to F7 (decision 2301): what serves every unit is readable, but closed, for a role limited to one unit.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiClientListCard } from "../ApiClientListCard";
import { EMPTY_SPACE_FORM } from "../BookableSpaceForm";
import { BookableSpaceFields } from "../BookableSpaceFields";
import { ChainOfCustodyBlock } from "../panels/LoanTimeline";
import { MaterialCataloguePanel } from "../panels/machine/MaterialCataloguePanel";
import { TypeDocuments } from "../panels/machine/typeWizard/TypeDocuments";
import { TemplateCataloguePanel } from "../panels/machine/typeWizard/TemplateCataloguePanel";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

const NOTE = /limited to one unit, so you can't change this/;
const template = { id: null, key: "laser", name: "Laser cutter", description: "", category: "", icon: "", is_builtin: true, customised: false, is_active: true,
  spec: { consumables: [] } };

beforeEach(() => { request.mockReset().mockImplementation(async path => path.includes("machine-type-templates") ? [template]
  : path.includes("chain-of-custody") ? { product_id: 5, product_name: "Drill", tracking_mode: "quantity", limit: 200, truncated: false, events: [], asset_groups: [], quantity_summary: null }
  : { count: 1, next: null, previous: null, results: [{ id: 1, name: "Plywood", colours: ["Birch"], is_active: true }] }); });

function show(limited: boolean, node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["staff", "makerspaces"], [{ id: 2, staff_limited: limited }]);
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

describe.each([[true], [false]])("a role limited to one unit: %s", limited => {
  it("materials", async () => {
    show(limited, <MaterialCataloguePanel makerspaceId={2} typeId={1} custom={false} materialsEnabled intakeEnabled={false} />);
    const toggle = await screen.findByRole("button", { name: "Disable" });
    expect((toggle as HTMLButtonElement).disabled).toBe(limited);
    expect(screen.queryByRole("button", { name: "Add material" }) === null).toBe(limited);
    expect(screen.queryByText(NOTE) !== null).toBe(limited);
  });

  it("machine type templates", async () => {
    show(limited, <TemplateCataloguePanel makerspaceId={2} />);
    const edit = await screen.findByText("Customise a copy");
    expect(edit.matches(":disabled")).toBe(limited);
    expect(screen.queryByText(NOTE) !== null).toBe(limited);
  });

  it("a machine type's documents can be opened, and changed by whole-space staff only", async () => {
    request.mockResolvedValue([{ id: 3, title: "Manual", original_filename: "m.pdf", content_type: "application/pdf", size_bytes: 2048, member_visible: true, created_at: "2026-11-01T00:00:00Z" }]);
    show(limited, <TypeDocuments makerspaceId={2} typeId={9} />);
    expect(await screen.findByRole("button", { name: "Open Manual" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Delete Manual" }) === null).toBe(limited);
    expect(screen.queryByRole("button", { name: "Upload" }) === null).toBe(limited);
    expect(screen.queryByText(NOTE) !== null).toBe(limited);
  });

  it("API clients", async () => {
    const none = { deletePending: false, deleteError: null, rotatePending: false, rotateError: null, scopeOptions: [], scopesLoading: false, scopesError: null,
      scopeUpdatePending: false, scopeUpdateError: null, onDelete: vi.fn(), onRotate: vi.fn(), onScopesUpdate: vi.fn() };
    show(limited, <ApiClientListCard {...none} makerspaceId={2} canManageMakerspace clientsLoading={false} clientsError={null} requests={undefined}
      clients={[{ id: 1, label: "Site", client_id: "abc", client_type: "server", allowed_origins: [], scopes: [], is_active: true, created_at: "2026-12-01T00:00:00Z", last_seen_at: null } as never]} />);
    expect((await screen.findByRole("button", { name: "Edit scopes" })).matches(":disabled")).toBe(limited);
    expect(screen.queryByText(NOTE) !== null).toBe(limited);
  });

  it("an item's chain of custody says whose loans are missing", async () => {
    show(limited, <ChainOfCustodyBlock productId={5} makerspaceId={2} />);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("No custody events yet.");
    expect(screen.queryByText(/you see only the loans of people in it/) !== null).toBe(limited);
  });

  it("a room's price", () => {
    show(limited, <BookableSpaceFields values={EMPTY_SPACE_FORM as never} set={vi.fn()} machineTypes={[]} pagination={null} changeAvailability={vi.fn()} priceLocked={limited}
      machineTime={{ available: false, picker: () => null }} />);
    expect(screen.getByRole("spinbutton", { name: /Booking price/ }).matches(":disabled")).toBe(limited);
    expect(screen.queryByText("Only staff of the whole space set the price.") !== null).toBe(limited);
  });
});
