import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { JoinGroupings } from "../../members/JoinGroupings";
import { rowToCondition } from "./SmartGroupsPanel";

const REGION = { id: 3, name: "Region", kind: "tree" as const, required: true, values: [
  { id: 10, name: "South", parent_id: null }, { id: 11, name: "Kochi", parent_id: 10 }, { id: 12, name: "North", parent_id: null }] };

describe("rowToCondition", () => {
  const base = { negate: false, field: "grouping", dimension: "", value: "", key: "" };
  it("is null while the row is incomplete", () => {
    expect(rowToCondition(base)).toBeNull();
    expect(rowToCondition({ ...base, field: "answer", key: "craft" })).toBeNull();
  });
  it("builds the server leaf and wraps a negated row in not", () => {
    expect(rowToCondition({ ...base, dimension: "3", value: "10" })).toEqual({ field: "grouping", dimension: 3, op: "in", value: [10] });
    expect(rowToCondition({ ...base, field: "expires", value: "30", negate: true })).toEqual({ not: { field: "expires", op: "within_next_days", value: 30 } });
    expect(rowToCondition({ ...base, field: "age_min", value: "18" })).toEqual({ field: "age", op: "gte", value: 18 });
  });
});

describe("JoinGroupings", () => {
  it("renders nothing without dimensions", () => {
    const { container } = render(<JoinGroupings dimensions={[]} value={{}} onChange={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
  it("lists a tree in outline order and reports the chosen value by dimension id", () => {
    const onChange = vi.fn();
    render(<JoinGroupings dimensions={[REGION]} value={{}} onChange={onChange} />);
    const select = screen.getByLabelText(/Region/);
    expect(select).toBeRequired();
    expect(Array.from(select.querySelectorAll("option")).map(option => option.textContent?.trim())).toEqual(["Choose…", "South", "Kochi", "North"]);
    fireEvent.change(select, { target: { value: "11" } });
    expect(onChange).toHaveBeenCalledWith({ "3": 11 });
  });
});
