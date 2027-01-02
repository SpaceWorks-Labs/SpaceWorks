import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { CustomFieldsEditor } from "./CustomFieldsEditor";
import type { CustomField } from "./types";

const question = (over: Partial<CustomField> = {}): CustomField => ({ key: "", label: "", type: "short_text", required: false, choices: [], help: "", visible_to: "staff_and_judges", ...over });
/** Types like a person: one key after the other, each on top of what the box shows by then. */
const type = (box: HTMLElement, text: string) => {
  for (const letter of text) fireEvent.change(box, { target: { value: (box as HTMLInputElement).value + letter } });
};
let latest: CustomField[] = [];
function Host({ start }: { start: CustomField[] }) {
  const [value, setValue] = useState(start); latest = value;
  return <CustomFieldsEditor label="Idea" value={value} onChange={setValue} />;
}

it("lets an organiser type choices with commas and spaces", () => {
  render(<Host start={[question({ type: "choice" })]} />);
  type(screen.getByLabelText("Question 1 choices"), "Red, Light blue");
  expect(latest[0].choices).toEqual(["Red", "Light blue"]);
});

it("takes the key from the whole label, and lets a key hold an underscore", () => {
  render(<Host start={[question(), question()]} />);
  type(screen.getByLabelText("Question 1"), "What stack?");
  fireEvent.blur(screen.getByLabelText("Question 1"));
  expect(latest[0].key).toBe("what_stack");
  type(screen.getByLabelText("Question 2 key"), "tech_stack");
  expect(latest[1].key).toBe("tech_stack");
});

it("keeps each question's typed choices when an earlier question goes", () => {
  render(<Host start={[question({ type: "choice", choices: ["A", "B"] }), question({ type: "choice", choices: ["C", "D"] })]} />);
  fireEvent.click(screen.getByRole("button", { name: "Remove question 1" }));
  expect((screen.getByLabelText("Question 1 choices") as HTMLInputElement).value).toBe("C, D");
});
