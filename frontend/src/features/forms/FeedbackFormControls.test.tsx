import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CustomFormBuilder } from "./CustomFormBuilder";
import { CustomFormFields } from "./CustomFormFields";
import type { CustomFormQuestion } from "./customFormTypes";

const answered: CustomFormQuestion = {
  id: "answered",
  label: "Would you return?",
  type: "yes_no",
  options: [],
  required: true,
};

describe("feedback form controls", () => {
  it("locks answered question content and excludes unsupported date questions", () => {
    render(<CustomFormBuilder
      value={[answered]}
      onChange={vi.fn()}
      allowedTypes={["short_text", "yes_no", "number"]}
      lockedQuestionIds={["answered"]}
      legend="Feedback questions"
    />);

    expect(screen.getByDisplayValue("Would you return?")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove" })).toBeDisabled();
    expect(screen.queryByRole("option", { name: "Date" })).toBeNull();
  });

  it("lets a required yes/no question distinguish No from an unanswered field", () => {
    const onChange = vi.fn();
    render(<CustomFormFields
      schema={[answered]}
      answers={{}}
      onChange={onChange}
    />);

    expect(screen.getByRole("radio", { name: "Yes" })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "No" })).not.toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "No" }));
    expect(onChange).toHaveBeenCalledWith({ answered: false });
  });
});
