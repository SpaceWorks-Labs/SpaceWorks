import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { InviteGroupingPresets } from "./InviteGroupingPresets";

const dimensions = { data: { dimensions: [
  { id: 1, name: "Region", archived: false, values: [{ id: 11, name: "North", path: "North", archived: false }, { id: 12, name: "Old", path: "Old", archived: true }] },
  { id: 2, name: "Gone", archived: true, values: [{ id: 21, name: "x", path: "x", archived: false }] },
  { id: 3, name: "Empty", archived: false, values: [] },
] } };
vi.mock("../groupings/groupingsApi", () => ({ useGroupingDimensions: () => dimensions }));

const show = (value: Record<string, number>, onChange = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><InviteGroupingPresets makerspaceId={3} value={value} onChange={onChange} /></QueryClientProvider>);
  return onChange;
};

describe("invite link grouping presets (decision 975)", () => {
  it("offers only live dimensions with live values and presets one", () => {
    const onChange = show({});
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(screen.queryByRole("option", { name: "Old" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "11" } });
    expect(onChange).toHaveBeenLastCalledWith({ "1": 11 });
  });

  it("clears a preset back to joiner-chooses", () => {
    const onChange = show({ "1": 11 });
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "" } });
    expect(onChange).toHaveBeenLastCalledWith({});
  });
});
