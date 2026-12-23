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
