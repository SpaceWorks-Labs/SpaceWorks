import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { hasUnsavedWork } from "../../lib/unsavedWork";
import { Modal } from "./Modal";

// leave-guard-r2 F3, decision 2317: the shared dialog notices typed text, so no form in a dialog has to.
const type = (name: string, value: string) => { const field = screen.getByLabelText(name); fireEvent.focusIn(field); fireEvent[field instanceof HTMLSelectElement ? "change" : "input"](field, { target: { value } }); };
const ask = () => screen.queryByRole("dialog", { name: "Discard changes?" });
const close = { X: () => fireEvent.click(screen.getAllByRole("button", { name: "Close dialog" })[0]),
  Escape: () => fireEvent.keyDown(document, { key: "Escape" }),
  backdrop: () => { const layer = document.querySelector(".sw-overlay-layer")!; fireEvent.mouseDown(layer); fireEvent.click(layer); } };

it.each(["X", "Escape", "backdrop"] as const)("%s asks once text is typed; Keep editing keeps it, Discard closes", async way => {
  const onClose = vi.fn();
  render(<Modal open onClose={onClose} title="Note"><textarea aria-label="Note text" defaultValue="Old" /></Modal>);
  expect(hasUnsavedWork()).toBe(false);
  type("Note text", "A long note");
  expect(hasUnsavedWork()).toBe(true);
  close[way]();
  expect(ask()).toHaveAccessibleDescription("Your unsaved changes will be lost.");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(ask()).toBeNull());
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Note text")).toHaveValue("A long note");
  close[way]();
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(onClose).toHaveBeenCalledOnce();
});

it.each(["X", "Escape", "backdrop"] as const)("%s closes at once when nothing was typed", way => {
  const onClose = vi.fn();
  render(<Modal open onClose={onClose} title="Note"><textarea aria-label="Note text" defaultValue="Loaded" /></Modal>);
  fireEvent.focusIn(screen.getByLabelText("Note text"));
  close[way]();
  expect(onClose).toHaveBeenCalledOnce();
});

it("text put back to what it was is no change", () => {
  const onClose = vi.fn();
  render(<Modal open onClose={onClose} title="Note"><input aria-label="Name" defaultValue="Drill" /></Modal>);
  type("Name", "Drill 2"); type("Name", "Drill");
  expect(hasUnsavedWork()).toBe(false);
  close.Escape();
  expect(onClose).toHaveBeenCalledOnce();
});

it("choices, searches, codes and passwords are not typed work; a date is", () => {
  render(<Modal open onClose={vi.fn()} title="Mixed"><input type="search" aria-label="Find" /><input type="password" aria-label="Password" />
    <input autoComplete="one-time-code" aria-label="Code" /><input role="combobox" aria-expanded="false" aria-controls="x" aria-label="Person" /><input type="range" aria-label="Zoom" />
    <select aria-label="Kind"><option>a</option><option>b</option></select><input type="date" aria-label="Due" /></Modal>);
  type("Find", "saw"); type("Password", "x"); type("Code", "123"); type("Person", "Asha"); type("Zoom", "3"); type("Kind", "b");
  expect(hasUnsavedWork()).toBe(false);
  type("Due", "2026-12-31");
  expect(hasUnsavedWork()).toBe(true);
});

it("nothing is left when the dialog closes, clears its form after a save, or shows its result", () => {
  function Form({ open = true }: { open?: boolean }) {
    const [text, setText] = useState(""); const [done, setDone] = useState(false);
    return <Modal open={open} onClose={vi.fn()} title="Add">{done ? <p>Added</p> : <input aria-label="Name" value={text} onChange={event => setText(event.target.value)} />}
      <button onClick={() => setText("")}>Clear</button><button onClick={() => setDone(true)}>Finish</button></Modal>;
  }
  const view = render(<Form />);
  type("Name", "Saw");
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Clear" }));
  expect(hasUnsavedWork()).toBe(false);
  type("Name", "Saw");
  fireEvent.click(screen.getByRole("button", { name: "Finish" }));
  expect(hasUnsavedWork()).toBe(false);
  view.unmount();
  const again = render(<Form />);
  type("Name", "Saw");
  again.rerender(<Form open={false} />);
  expect(hasUnsavedWork()).toBe(false);
});

it("a nested dialog's text is its own, never the outer one's", async () => {
  const outer = vi.fn();
  function Nested() {
    const [inner, setInner] = useState(true);
    return <Modal open onClose={outer} title="Outer"><input aria-label="Outer text" />
      <Modal open={inner} onClose={() => setInner(false)} title="Inner"><input aria-label="Inner text" /><button onClick={() => setInner(false)}>Cancel inner</button></Modal></Modal>;
  }
  render(<Nested />);
  type("Inner text", "typed");
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel inner" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
  close.Escape();
  expect(outer).toHaveBeenCalledOnce();
});

it("the opt-out never asks, a caller's own text wins, and a running save is not interrupted", () => {
  const onClose = vi.fn();
  const body = <input aria-label="Name" />;
  const view = render(<Modal open guardTyping={false} onClose={onClose} title="Filters">{body}</Modal>);
  type("Name", "x"); close.Escape();
  expect(onClose).toHaveBeenCalledOnce();
  view.unmount();
  const own = render(<Modal open confirmDiscard="This item is not saved." onClose={onClose} title="Item">{body}</Modal>);
  type("Name", "x"); close.Escape();
  expect(ask()).toHaveAccessibleDescription("This item is not saved.");
  own.unmount();
  render(<Modal open busy onClose={onClose} title="Item">{body}</Modal>);
  type("Name", "x"); close.Escape();
  expect(ask()).toBeNull();
  expect(onClose).toHaveBeenCalledOnce();
});
