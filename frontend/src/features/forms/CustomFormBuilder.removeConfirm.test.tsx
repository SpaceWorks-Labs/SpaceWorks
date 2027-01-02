import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CustomFormBuilder } from "./CustomFormBuilder";
import type { CustomFormQuestion } from "./customFormTypes";

const written: CustomFormQuestion = { id: "q_written", label: "Dietary needs", type: "single_choice", options: ["None", "Vegan"], required: false };
const untouched: CustomFormQuestion = { id: "q_blank", label: "", type: "short_text", options: [], required: false };

// Line-web-02-r2 F13 (P6-F14): removing a legacy form question with content asks for confirmation first.
describe("legacy custom form question removal", () => {
  it("asks before removing a question with text and removes it only on confirmation", () => {
    const onChange = vi.fn();
    render(<CustomFormBuilder value={[written, untouched]} onChange={onChange} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[0]);
    expect(onChange).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("This removes question 1 and its choices from the form.")).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[0]);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove question" }));
    expect(onChange).toHaveBeenCalledWith([untouched]);
  });

  it("removes an untouched question straight away", () => {
    const onChange = vi.fn();
    render(<CustomFormBuilder value={[written, untouched]} onChange={onChange} />);
    // The written question's choices carry their own "Remove" buttons, so the untouched question's is the last.
    fireEvent.click(screen.getAllByRole("button", { name: "Remove" }).at(-1)!);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onChange).toHaveBeenCalledWith([written]);
  });
});
