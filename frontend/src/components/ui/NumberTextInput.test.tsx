import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { numberTextProblem, NumberTextInput } from "./NumberTextInput";

function Form({ start = "", onSave, ...box }: { start?: string; onSave: (text: string) => void; money?: boolean; currency?: string; decimals?: number }) {
  const [value, setValue] = useState(start);
  return <form onSubmit={event => { event.preventDefault(); onSave(value); }}>
    <label>Amount<NumberTextInput {...box} value={value} onChange={setValue} /></label><button type="submit">Save</button></form>;
}
const type = (text: string) => fireEvent.change(screen.getByLabelText("Amount"), { target: { value: text } });
const press = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));

it.each([["1e3", {}], ["2.5", {}], ["1.000", { money: true, currency: "USD" }], ["-5", { money: true, currency: "USD" }], ["1.2345", { decimals: 3 }]])(
  "refuses %s and keeps it on screen (line-web-04b r6)", (text, box) => {
    const save = vi.fn();
    render(<Form onSave={save} {...box} />);
    type(text); press();
    expect(save).not.toHaveBeenCalled();
    expect((screen.getByLabelText("Amount") as HTMLInputElement).value).toBe(text);
    expect(screen.getByLabelText("Amount")).toHaveAttribute("data-number-blank", "unreadable");
  });

it("sends a clear number as typed, and an emptied optional box as empty", () => {
  const save = vi.fn();
  render(<Form onSave={save} money currency="USD" />);
  type("12.50"); press();
  expect(save).toHaveBeenLastCalledWith("12.50");
  type(""); press();
  expect(save).toHaveBeenLastCalledWith("");
});

it("refuses text the browser could not read instead of taking it as empty", () => {
  const save = vi.fn();
  render(<Form onSave={save} money currency="USD" />);
  const box = screen.getByLabelText("Amount");
  type("7");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  type("");
  expect(box).toHaveAttribute("data-number-blank", "unreadable");
  expect((box as HTMLInputElement).validationMessage).not.toBe("");
});

it("always accepts the stored value it opened with, and yen written with spare zeros", () => {
  const save = vi.fn();
  render(<Form start="5.000" onSave={save} money currency="USD" />);
  press();
  expect(save).toHaveBeenCalledWith("5.000");
  expect(numberTextProblem("1500.00", { money: true, currency: "JPY" })).toBeNull();
  expect(numberTextProblem("1.500", { money: true, currency: "KWD" })).toBeNull();
  expect(numberTextProblem("", { decimals: 0 })).toBeNull();
});

it("shows a field the stored record lacks as an empty box", () => {
  render(<NumberTextInput aria-label="Amount" money value={undefined} onChange={vi.fn()} />);
  expect(screen.getByLabelText("Amount")).toHaveValue(null);
  expect(screen.getByLabelText("Amount")).not.toHaveAttribute("aria-invalid", "true");
});
