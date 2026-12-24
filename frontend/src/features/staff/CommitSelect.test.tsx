import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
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

// screens-01b-r2 F7: the button vanished under the keyboard, and nothing said that the choice was only waiting.
it("says a waiting choice is not saved, and gives the focus back once it is", () => {
  const Host = () => {
    const [saving, setSaving] = useState(false);
    return <><p id="hint">Who may join.</p><button onClick={() => setSaving(false)}>Saved</button>
      <CommitSelect aria-label="Policy" aria-describedby="hint" value="open" disabled={saving} onCommit={() => setSaving(true)}>
        <option value="open">Open</option><option value="closed">Closed</option></CommitSelect></>;
  };
  render(<Host />);
  const select = screen.getByRole("combobox", { name: "Policy" });
  expect(select).toHaveAccessibleDescription("Who may join.");
  fireEvent.keyDown(select, { key: "ArrowDown" });
  fireEvent.change(select, { target: { value: "closed" } });
  expect(screen.getByRole("status")).toHaveTextContent("Not saved yet");
  expect(select).toHaveAccessibleDescription("Who may join. Not saved yet");
  const save = screen.getByRole("button", { name: "Save this choice" });
  save.focus();
  fireEvent.click(save);
  expect(screen.queryByText("Not saved yet")).toBeNull();
  expect(select).toBeDisabled();
  (document.activeElement as HTMLElement | null)?.blur(); // a browser drops the focus of a disabled control
  fireEvent.click(screen.getByRole("button", { name: "Saved" }));
  expect(select).toHaveFocus();
});

it("gives the focus back at once when the caller does not disable the select", () => {
  show(vi.fn());
  const select = screen.getByRole("combobox", { name: "Policy" });
  fireEvent.keyDown(select, { key: "ArrowDown" });
  fireEvent.change(select, { target: { value: "closed" } });
  const save = screen.getByRole("button", { name: "Save this choice" });
  save.focus();
  fireEvent.click(save);
  expect(select).toHaveFocus();
});
