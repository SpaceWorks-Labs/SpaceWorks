import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { CommitNumber } from "./CommitNumber";

function Box({ min, max, onCommit, start = 50 }: { min: number; max?: number; onCommit: (value: number) => void; start?: number }) {
  const [value, setValue] = useState(start);
  return <CommitNumber live label="Places" min={min} max={max} value={value} onCommit={next => { setValue(next); onCommit(next); }} />;
}
const type = (value: string) => fireEvent.change(screen.getByLabelText("Places"), { target: { value } });

it("keeps what is typed: clearing 50 and typing 80 gives 80 (F18)", () => {
  const commit = vi.fn();
  render(<Box min={1} onCommit={commit} />);
  type(""); expect(screen.getByLabelText("Places")).toHaveDisplayValue("");
  type("8"); type("80");
  expect(screen.getByLabelText("Places")).toHaveValue(80);
  expect(commit).toHaveBeenLastCalledWith(80);
});

it("waits for a number inside the limits, then clamps only on leaving the box", () => {
  const commit = vi.fn();
  render(<Box min={20} max={100} onCommit={commit} />);
  type("6"); expect(commit).not.toHaveBeenCalled(); expect(screen.getByLabelText("Places")).toHaveValue(6);
  type("60"); expect(commit).toHaveBeenLastCalledWith(60);
  type("600"); fireEvent.blur(screen.getByLabelText("Places"));
  expect(commit).toHaveBeenLastCalledWith(100); expect(screen.getByLabelText("Places")).toHaveValue(100);
  type(""); fireEvent.blur(screen.getByLabelText("Places"));
  expect(screen.getByLabelText("Places")).toHaveValue(100);
});
