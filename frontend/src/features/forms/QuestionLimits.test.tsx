import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { QuestionEditor } from "./QuestionEditor";
import type { Question } from "./types";

let latest: Question;
function Harness({ initial }: { initial: Question }) {
  const [question, setQuestion] = useState(initial);
  latest = question;
  return <QuestionEditor question={question} earlier={[]} onChange={setQuestion} />;
}

it("takes the file size in megabytes and keeps bytes", () => {
  render(<Harness initial={{ id: "f", label: "CV", type: "file", file: { purpose: "stage_form_file", max_files: 1, max_bytes_each: 10485760 } } as Question} />);
  const size = screen.getByLabelText(/Maximum size per file \(MB\)/);
  expect(size).toHaveValue(10);
  fireEvent.change(size, { target: { value: "5" } });
  expect(latest.file?.max_bytes_each).toBe(5242880);
  expect(size).toHaveValue(5);
});

it("takes amounts as money and keeps minor units", () => {
  render(<Harness initial={{ id: "m", label: "Budget", type: "money", money: { currencies: ["EUR"] } }} />);
  fireEvent.change(screen.getByLabelText(/Smallest amount/), { target: { value: "10.00" } });
  expect(latest.money).toMatchObject({ currencies: ["EUR"], min_minor: 1000 });
  fireEvent.change(screen.getByLabelText(/Smallest amount/), { target: { value: "" } });
  expect(latest.money?.min_minor).toBeUndefined();
});

it("shows what one limit means in each currency", () => {
  render(<Harness initial={{ id: "m", label: "Budget", type: "money", money: { currencies: ["EUR", "JPY"], min_minor: 1000 } }} />);
  expect(screen.getByText(/For each currency:/)).toHaveTextContent(/10\.00.*1,000/);
});

it("uses plain words for who answers and for the options", () => {
  render(<Harness initial={{ id: "c", label: "Size", type: "single_choice", options: [{ id: "a", label: "S" }] }} />);
  expect(screen.getByRole("group", { name: "Answer options" })).toBeVisible();
  expect(screen.getByLabelText("Who fills this in")).toHaveDisplayValue("The member");
  expect(screen.queryByText(/Stable|Server-generated|minor units/)).toBeNull();
});

it("names an emptied or unreadable file size at the box and never keeps the old size (line-web-04b-r5)", () => {
  render(<Harness initial={{ id: "f", label: "CV", type: "file", file: { purpose: "stage_form_file", max_files: 1, max_bytes_each: 10485760 } } as Question} />);
  const size = screen.getByLabelText(/Maximum size per file \(MB\)/);
  fireEvent.change(size, { target: { value: "" } });
  expect(latest.file?.max_bytes_each).toBeNaN();
  expect(screen.getByText("Enter a number.")).toBeVisible();
  // a box already empty gives no change event, so it holds a number before the unreadable text (line-web-04b-r5)
  fireEvent.change(size, { target: { value: "3" } });
  Object.defineProperty(size, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(size, { target: { value: "" } });
  expect(latest.file?.max_bytes_each).toBeNaN();
  expect(screen.getByText("Enter a valid number.")).toBeVisible();
  Object.defineProperty(size, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(size, { target: { value: "2.5" } });
  expect(latest.file?.max_bytes_each).toBe(2621440);
  expect(size).toHaveValue(2.5);
});

it("keeps an empty limit as none and names unreadable or part-number text at the box (line-web-04b-r5)", () => {
  render(<Harness initial={{ id: "t", label: "Bio", type: "short_text", bounds: { max_length: 50 } }} />);
  const max = screen.getByRole("spinbutton", { name: "Maximum length" });
  fireEvent.change(max, { target: { value: "" } });
  expect(latest.bounds?.max_length).toBeUndefined();
  // a box already empty gives no change event, so it holds a number before the unreadable text (line-web-04b-r5)
  fireEvent.change(max, { target: { value: "3" } });
  Object.defineProperty(max, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(max, { target: { value: "" } });
  expect(latest.bounds?.max_length).toBeNaN();
  expect(max).toHaveAccessibleDescription("Enter a whole number.");
  Object.defineProperty(max, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(max, { target: { value: "1.5" } });
  expect(max).toHaveAccessibleDescription("Enter a whole number.");
  fireEvent.change(max, { target: { value: "80" } });
  expect(latest.bounds?.max_length).toBe(80);
  expect(max).not.toHaveAccessibleDescription();
});
