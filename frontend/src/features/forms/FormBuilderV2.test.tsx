import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FormBuilderV2 } from "./FormBuilderV2";
import { QuizQuestionEditor } from "./QuizQuestionEditor";

it("uses the supplied currency for a new money question", () => {
  const change = vi.fn();
  render(<FormBuilderV2 value={{ schema_version: 2, form_id: "cost", revision: 1, questions: [] }}
    onChange={change} currency="EUR" />);
  fireEvent.change(screen.getByLabelText("Question type"), { target: { value: "money" } });
  fireEvent.click(screen.getByRole("button", { name: "Add question" }));
  expect(change).toHaveBeenCalledWith(expect.objectContaining({ questions: [
    expect.objectContaining({ money: expect.objectContaining({ currencies: ["EUR"] }) }),
  ] }));
});

it("preserves spaces and newlines in a quiz answer key until blur", () => {
  const change = vi.fn();
  render(<QuizQuestionEditor question={{ id: "city", label: "City", type: "short_text", quiz: { points: 1 } }} onChange={change} />);
  const input = screen.getByLabelText(/Accepted answers/);
  fireEvent.change(input, { target: { value: "New " } });
  expect(input).toHaveValue("New ");
  fireEvent.change(input, { target: { value: "New York\n" } });
  expect(input).toHaveValue("New York\n");
  fireEvent.change(input, { target: { value: "New York\nNYC" } });
  fireEvent.blur(input);
  expect(change).toHaveBeenLastCalledWith(expect.objectContaining({ quiz: { points: 1, correct: ["New York", "NYC"] } }));
});
