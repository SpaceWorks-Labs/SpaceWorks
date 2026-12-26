import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { hasBlankNumber } from "../../components/ui/NumberInput";
import { QuizQuestionEditor } from "./QuizQuestionEditor";
import type { Question } from "./types";

let latest: Question;
function Harness() {
  const [question, setQuestion] = useState<Question>({ id: "n", type: "number", label: "Volts", quiz: { points: 2, correct: 12, tolerance: 0.5 } });
  latest = question;
  return <QuizQuestionEditor question={question} onChange={setQuestion} />;
}

// line-web-04b-r5: a tolerance the browser cannot read was saved as "no tolerance".
it("keeps empty as no tolerance and names unreadable text at the box so the test is not saved", () => {
  render(<Harness />);
  const box = screen.getByRole("spinbutton", { name: "Allowed difference (tolerance)" });
  fireEvent.change(box, { target: { value: "" } });
  expect(latest.quiz).not.toHaveProperty("tolerance");
  // a box already empty gives no change event, so it holds a number before the unreadable text (line-web-04b-r5)
  fireEvent.change(box, { target: { value: "1" } });
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(box, { target: { value: "" } });
  expect(latest.quiz?.tolerance).toBeNaN();
  expect(hasBlankNumber(latest)).toBe(true);
  expect(box).toHaveAccessibleDescription("Enter a valid number.");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(box, { target: { value: "0.25" } });
  expect(latest.quiz?.tolerance).toBe(0.25);
  expect(box).not.toHaveAccessibleDescription();
});
