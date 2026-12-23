import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { CommitSelect } from "./CommitSelect";

const show = (onCommit: (value: string) => void) => render(<CommitSelect aria-label="Policy" value="open" onCommit={onCommit}>
  <option value="open">Open</option><option value="request">Request</option><option value="closed">Closed</option>
</CommitSelect>);

it("waits for the button when the keyboard moved through the options (WCAG 3.2.2)", () => {
  const commit = vi.fn();
  show(commit);
  const select = screen.getByRole("combobox", { name: "Policy" });
  for (const value of ["request", "closed"]) { fireEvent.keyDown(select, { key: "ArrowDown" }); fireEvent.change(select, { target: { value } }); }
  expect(commit).not.toHaveBeenCalled();
  expect(select).toHaveValue("closed");
  fireEvent.click(screen.getByRole("button", { name: "Save this choice" }));
  expect(commit).toHaveBeenCalledExactlyOnceWith("closed");
});

it("acts at once when an option is picked with a pointer, and forgets a choice taken back", () => {
  const commit = vi.fn();
  show(commit);
  const select = screen.getByRole("combobox", { name: "Policy" });
  fireEvent.keyDown(select, { key: "ArrowDown" });
  fireEvent.change(select, { target: { value: "request" } });
  fireEvent.keyDown(select, { key: "ArrowUp" });
  fireEvent.change(select, { target: { value: "open" } });
  expect(screen.queryByRole("button")).toBeNull();
  fireEvent.pointerDown(select);
  fireEvent.change(select, { target: { value: "closed" } });
  expect(commit).toHaveBeenCalledExactlyOnceWith("closed");
});
