import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BulkImportMapStep } from "./BulkImportMapStep";
import { fields } from "./BulkImportHelpers";
import { templateCsv } from "./bulkImportFieldLabels";

it("matches columns by translated names and folds rare fields under Advanced (persona-fx-lending F12)", () => {
  render(<BulkImportMapStep headers={["Name", "Menge"]} mapping={{ name: "Name" }} onChange={vi.fn()} />);
  expect(screen.getByLabelText("Item name")).toBeVisible();
  expect(screen.queryByText("public self checkout enabled")).toBeNull();
  expect(screen.getByText("Advanced").closest("details")).not.toHaveAttribute("open");
  expect(templateCsv(fields).split("\n")[0]).toContain("name,total_quantity");
  expect(templateCsv(fields)).not.toContain("image_key");
});
