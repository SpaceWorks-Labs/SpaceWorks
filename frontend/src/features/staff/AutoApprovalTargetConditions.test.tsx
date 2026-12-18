import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AutoApprovalTargetConditions } from "./AutoApprovalTargetConditions";

vi.mock("./groupings/groupingsApi", () => ({
  useSmartGroups: (_id: number, enabled: boolean) => ({ data: enabled ? [{ id: 5, name: "Alumni", archived: false }, { id: 6, name: "Old", archived: true }] : undefined }),
}));
vi.mock("./units/UnitPicker", () => ({
  UnitPicker: ({ value, onChange, label }: { value: number | null; onChange: (id: number | null) => void; label: string }) =>
    <label>{label}<select value={value ?? ""} onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}>
      <option value="">none</option><option value="9">North</option></select></label>,
}));

const show = (features: string[], conditions = [] as { type: string; smart_group_id?: number; unit_id?: number }[], onChange = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><AutoApprovalTargetConditions makerspaceId={3} features={features}
    conditions={conditions} onChange={onChange} /></QueryClientProvider>);
  return onChange;
};

describe("auto-approval smart-group and unit conditions (decision 975)", () => {
  it("renders nothing while neither switch is on", () => {
    show([]);
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("picks a smart group, offers no archived group, and clears it again", () => {
    const onChange = show(["membership.groupings"]);
    expect(screen.queryByRole("option", { name: "Old" })).toBeNull();
    fireEvent.change(screen.getByLabelText(/Already a member of the smart group/), { target: { value: "5" } });
    expect(onChange).toHaveBeenLastCalledWith([{ type: "smart_group", smart_group_id: 5 }]);
    fireEvent.change(screen.getByLabelText(/Already a member of the smart group/), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it("picks a unit and keeps the other conditions", () => {
    const onChange = show(["membership.units"], [{ type: "verified_email" }]);
    fireEvent.change(screen.getByLabelText(/Chose this unit/), { target: { value: "9" } });
    expect(onChange).toHaveBeenLastCalledWith([{ type: "verified_email" }, { type: "unit", unit_id: 9 }]);
  });
});
