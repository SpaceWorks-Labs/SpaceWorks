import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { CustomAnswersView } from "./CustomAnswersView";

it("shows frozen choice and grid labels without exposing option IDs", () => {
  const { container } = render(<CustomAnswersView snapshot={{ version: 2, form_id: "answers", form_revision: 3, answers: [
    { id: "a", label: "Material", type: "single_choice", value: { option_id: "option-x" }, display_labels: ["Wood"] },
    { id: "b", label: "Day", type: "grid_single", value: { "row-0": "col-0" }, display_labels: ["Monday: Morning"] },
    { id: "c", label: "Old answer", type: "dropdown", value: { option_id: "unknown-option-id" } },
  ] }} />);
  expect(screen.getByText("Wood")).toBeVisible();
  expect(screen.getByText("Monday: Morning")).toBeVisible();
  expect(screen.getByText("Answer unavailable")).toBeVisible();
  expect(container).not.toHaveTextContent(/option-x|unknown-option-id|col-0/);
});
