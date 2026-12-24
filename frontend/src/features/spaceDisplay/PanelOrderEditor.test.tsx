import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { PanelOrderEditor } from "./PanelOrderEditor";

function Harness() {
  const [value, setValue] = useState(["a", "b", "c", "d"]);
  return <PanelOrderEditor legend="Sections" all={["a", "b", "c", "d"]} value={value} label={(k) => k.toUpperCase()} onChange={setValue} />;
}

it("P4-F11: moving a row to the top by keyboard keeps focus in that row and announces its position", () => {
  render(<Harness />);
  const up = screen.getByRole("button", { name: "Move C up" });
  up.focus();
  fireEvent.click(up);
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move C up" }));
  fireEvent.click(screen.getByRole("button", { name: "Move C up" }));
  // C is now first: its up arrow is disabled, so focus moves to its down arrow, not the page body.
  expect(screen.getByRole("button", { name: "Move C up" })).toBeDisabled();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Move C down" }));
  expect(screen.getByRole("status")).toHaveTextContent("C, position 1 of 4");
});

it("r2 F9: after an arrow move, unticking a row above does not pull focus back to that arrow", () => {
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "Move C up" }));
  const untick = screen.getAllByRole("checkbox")[0];
  untick.focus();
  fireEvent.click(untick);
  expect(document.activeElement).not.toBe(screen.getByRole("button", { name: "Move C up" }));
  expect(document.activeElement).not.toBe(screen.getByRole("button", { name: "Move C down" }));
});
