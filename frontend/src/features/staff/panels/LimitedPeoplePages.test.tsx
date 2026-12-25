import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Makerspace } from "./shared";
import { LimitedPeopleTab } from "./LimitedPeoplePages";

vi.mock("../units/MembersUnitsTab", () => ({ MembersUnitsTab: ({ canManageUnits }: { canManageUnits: boolean }) => <p>units:{String(canManageUnits)}</p> }));
vi.mock("../../organizations/idProgrammes/ProgrammesTab", () => ({ ProgrammesTab: () => <p>programmes</p> }));
// The unit limit itself is covered in units/unitLimit.test.tsx.
vi.mock("../units/unitLimit", () => ({ useUnitLimited: () => false }));
vi.mock("./memberCards/DesignTab", () => ({ DesignTab: () => <p>design</p> }));
vi.mock("../opsPresentation", () => ({
  useOpsTabs: (_key: string, choices: { key: string; label: string }[], fallback: string) =>
    ({ active: choices.some(choice => choice.key === fallback) ? fallback : choices[0]?.key ?? fallback, tabs: choices, onClickCapture: () => undefined }),
}));

const space = (features: string[] = []) => ({ id: 4, enabled_features: features } as unknown as Makerspace);
const show = (activeTab: string, actions: string[], features: string[] = [], allowed = ["members", "cards"]) =>
  render(<LimitedPeopleTab activeTab={activeTab} makerspace={space(features)} actions={actions} isSuperadmin={false} allowedTabs={allowed} />);

// UI-FIX-ROLES M2: the pages a role holding only a unit, ID-programme or design-approval action reaches.
describe("LimitedPeopleTab", () => {
  it("shows the unit tree alone on Members for a unit-only role", () => {
    show("members", ["view_member_units"]);
    expect(screen.getByText("units:false")).toBeInTheDocument();
  });

  it("lets a unit manager edit the tree", () => {
    show("members", ["manage_member_units"]);
    expect(screen.getByText("units:true")).toBeInTheDocument();
  });

  it("renders nothing on Members for the full members manager (the full panel owns that tab)", () => {
    const { container } = show("members", ["manage_members"]);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the limited ID programmes entry only while its switch is on", async () => {
    const off = show("cards", ["view_id_programmes"]);
    expect(screen.getByText("No card pages are switched on for your role in this space.")).toBeInTheDocument();
    expect(screen.queryByText("programmes")).toBeNull();
    off.unmount();
    show("cards", ["view_id_programmes"], ["membership.id_programmes"]);
    expect(await screen.findByText("programmes")).toBeInTheDocument();
  });

  it("shows the card design page to an approver", async () => {
    show("cards", ["approve_card_designs"]);
    expect(await screen.findByText("design")).toBeInTheDocument();
  });

  it("leaves Cards to the full panel for a card manager, and ignores tabs the actor may not open", () => {
    expect(show("cards", ["manage_member_cards"]).container).toBeEmptyDOMElement();
    expect(show("cards", ["approve_card_designs"], [], ["members"]).container).toBeEmptyDOMElement();
  });
});
