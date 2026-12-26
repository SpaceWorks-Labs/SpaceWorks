import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { NumberInput } from "./NumberInput";

function Form({ onSave, step }: { onSave: (value: number) => void; step?: string }) {
  const [value, setValue] = useState(30);
  return <form onSubmit={event => { event.preventDefault(); onSave(value); }}>
    <label>Days<NumberInput min={0} step={step} value={value} onChange={setValue} /></label><button type="submit">Save</button></form>;
}

it("an emptied number box stays empty and cannot be saved as 0 (screens-01b F13)", () => {
  const save = vi.fn();
  render(<Form onSave={save} />);
  const box = screen.getByLabelText("Days");
  fireEvent.change(box, { target: { value: "" } });
  expect(box).toHaveValue(null);
  expect(box).toHaveAttribute("aria-invalid", "true");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(save).not.toHaveBeenCalled();
  fireEvent.change(box, { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(save).toHaveBeenCalledWith(0);
});

it("r5 F5: \".5\" is 0.5 and stays as typed, and refused text such as \"1e3\" stays on screen to be corrected", () => {
  const save = vi.fn();
  render(<Form onSave={save} step="any" />); // without a step the browser itself refuses a fraction
  const box = screen.getByLabelText("Days") as HTMLInputElement;
  fireEvent.change(box, { target: { value: ".5" } });
  expect(box.value).toBe(".5");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(save).toHaveBeenLastCalledWith(0.5);
  fireEvent.change(box, { target: { value: "1e3" } });
  expect(box.value).toBe("1e3");
  expect(box).toHaveAttribute("aria-invalid", "true");
});
