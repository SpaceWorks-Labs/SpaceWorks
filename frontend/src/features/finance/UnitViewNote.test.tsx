import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useUnitLimited } from "../staff/units/unitLimit";
import { UnitViewNote } from "./UnitViewNote";

vi.mock("../staff/units/unitLimit", () => ({ useUnitLimited: vi.fn() }));

describe("unit view note (backend-B09-r3 F3)", () => {
  it("says what a unit's money figures leave out", () => {
    vi.mocked(useUnitLimited).mockReturnValue(true);
    render(<UnitViewNote makerspaceId={3} />);
    expect(screen.getByRole("note").textContent).toContain("Expenses and other receipts");
  });

  it("says nothing to whole-space staff", () => {
    vi.mocked(useUnitLimited).mockReturnValue(false);
    render(<UnitViewNote makerspaceId={3} />);
    expect(screen.queryByRole("note")).toBeNull();
  });
});
