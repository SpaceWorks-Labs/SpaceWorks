import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { NumberInput } from "./NumberInput";

function Form({ onSave }: { onSave: (value: number) => void }) {
  const [value, setValue] = useState(30);
  return <form onSubmit={event => { event.preventDefault(); onSave(value); }}>
    <label>Days<NumberInput min={0} value={value} onChange={setValue} /></label><button type="submit">Save</button></form>;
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
