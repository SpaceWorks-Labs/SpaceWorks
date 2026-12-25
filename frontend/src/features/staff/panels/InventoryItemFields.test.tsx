import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InventoryItemFields } from "./InventoryItemFields";
import { emptyForm } from "./InventoryPanelShared";
describe("public inventory visibility preview", () => {
 it.each([
  [{ is_public: false }, "Not in the public catalogue"],
  [{ public_availability_mode: "hidden" }, "Availability hidden"],
  [{ public_availability_mode: "exact_count", show_public_count: false }, "Limited"],
  [{ public_availability_mode: "exact_count", show_public_count: true }, "2 available"],
  [{ available_quantity: "0" }, "Unavailable"],
 ])("respects the public display gates: %s", (patch, label) => {
  render(<InventoryItemFields form={{ ...emptyForm, total_quantity: "20", available_quantity: "2", ...patch }} setForm={() => {}} categories={[]} />);
  expect(screen.getByText(label)).toBeInTheDocument();
 });
});

describe("r4 F4: an emptied count is never sent as 0", () => {
 it("names the empty reorder point and starting quantity and leaves them out of a payload as numbers", async () => {
  const { countProblems, payloadFromForm } = await import("./InventoryPanelShared");
  const form = { ...emptyForm, name: "Drill", reorder_point: "", total_quantity: "" };
  render(<InventoryItemFields form={form} setForm={() => {}} categories={[]} includeQuantities />);
  expect(screen.getByLabelText("Reorder point")).toHaveAccessibleDescription("Enter a number. Use 0 for none.");
  expect(screen.getByLabelText("Total quantity")).toHaveAccessibleDescription("Enter a number. Use 0 for none.");
  expect(Object.keys(countProblems(form, true)).sort()).toEqual(["reorder_point", "total_quantity"]);
  const body = payloadFromForm(form, true);
  expect(body.reorder_point).toBeNaN();
  expect(body.total_quantity).toBeNaN();
  expect(countProblems({ ...form, reorder_point: "0", total_quantity: "0" }, true)).toEqual({});
 });
});
