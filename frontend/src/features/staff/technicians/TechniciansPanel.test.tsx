import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { activatePseudoLocale, pseudo } from "../../../test/pseudoLocale";
import type { Makerspace } from "../panels/shared";
import { TechniciansPanel } from "./TechniciansPanel";
import type { Technician } from "./techniciansApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest: request }));

const tech = (over: Partial<Technician>): Technician => ({
  id: 4, kind: "external", person_id: null, name: "Ravi Repairs", email: "", phone: "", telegram_handle: "", channels: ["email"],
  notes: "", is_archived: false, coverage: [], consent: { email: true, telegram: false, whatsapp: false, sms: false }, opt_in_pending: false, ...over,
});
const space = { id: 3, name: "Lab", slug: "lab" } as Makerspace;

let restore: (() => void) | null = null;
beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue([tech({}), tech({ id: 5, kind: "in_house", name: "Mira",
    coverage: [{ kind: "inventory", id: null, label: "Inventory" }] as Technician["coverage"] })]);
});
afterEach(() => { restore?.(); restore = null; });

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <TechniciansPanel makerspace={space} canSetCoverage /></QueryClientProvider>);

describe("TechniciansPanel row meta (UX-B P2)", () => {
  it("says who each technician is and what they cover", async () => {
    show();
    expect(await screen.findByText("Contractor · No coverage set")).toBeInTheDocument();
    expect(screen.getByText("In-house · Inventory")).toBeInTheDocument();
  });

  it("translates the kind and the empty coverage", async () => {
    restore = activatePseudoLocale(["Contractor", "No coverage set", "In-house"]);
    show();
    expect(await screen.findByText(`${pseudo("Contractor")} · ${pseudo("No coverage set")}`)).toBeInTheDocument();
    expect(screen.getByText(`${pseudo("In-house")} · Inventory`)).toBeInTheDocument();
  });
});
