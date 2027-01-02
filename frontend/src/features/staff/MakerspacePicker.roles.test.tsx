import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { MakerspacePicker } from "./MakerspacePicker";
import type { Makerspace } from "./StaffPanels";

const makerspaces = [
  { id: 1, name: "Studio Alpha", public_code: "ALFA", slug: "alpha" },
  { id: 2, name: "Studio Beta", public_code: "BETA", slug: "beta" },
] as Makerspace[];
const roles: Record<number, string> = { 1: "Inventory Manager", 2: "Acme Collective (organization access)" };

describe("makerspace picker roles (UI-TENANCY P2-3)", () => {
  it("says what the person is in each space, including organization access", () => {
    render(<MemoryRouter><MakerspacePicker person makerspaces={makerspaces} loading={false} username="Sam" onSelect={vi.fn()} onSignOut={vi.fn()} roleFor={id => roles[id]} /></MemoryRouter>);
    expect(screen.getByText(/ALFA · Inventory Manager · Operate this/)).toBeVisible();
    expect(screen.getByText(/BETA · Acme Collective \(organization access\) · Operate this/)).toBeVisible();
  });
  it("keeps the plain row for the superadmin (no roleFor)", () => {
    render(<MemoryRouter><MakerspacePicker makerspaces={makerspaces} loading={false} username="Sam" onSelect={vi.fn()} onSignOut={vi.fn()} /></MemoryRouter>);
    expect(screen.getByText(/ALFA · Operate this/)).toBeVisible();
  });
});
