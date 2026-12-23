import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { AsyncSearchPicker } from "./AsyncSearchPicker";

const ann = { id: 1, label: "Ann Lee" };
const props = { label: "People", selected: [], onSearch: vi.fn() };

it("P4-F2: Enter picks nothing while a new search is loading and no stale option is the active descendant", () => {
  const onChange = vi.fn();
  render(<AsyncSearchPicker {...props} options={[ann]} loading onChange={onChange} />);
  const input = screen.getByRole("combobox", { name: "People" });
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "annx" } });
  expect(input).not.toHaveAttribute("aria-activedescendant");
  fireEvent.keyDown(input, { key: "Enter" });
  expect(onChange).not.toHaveBeenCalled();
});

it("P4-F2: Enter picks the highlighted result once loading is done", () => {
  const onChange = vi.fn();
  render(<AsyncSearchPicker {...props} options={[ann]} onChange={onChange} />);
  const input = screen.getByRole("combobox", { name: "People" });
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "ann" } });
  expect(input.getAttribute("aria-activedescendant")).toMatch(/option-1$/);
  fireEvent.keyDown(input, { key: "Enter" });
  expect(onChange).toHaveBeenCalledWith([ann]);
});

it("P4-F2: Escape closes the results even when the box has text, and keeps the text", () => {
  render(<AsyncSearchPicker {...props} options={[ann]} onChange={vi.fn()} />);
  const input = screen.getByRole("combobox", { name: "People" }) as HTMLInputElement;
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "ann" } });
  expect(screen.getByRole("listbox")).toBeInTheDocument();
  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  expect(input.value).toBe("ann");
});
