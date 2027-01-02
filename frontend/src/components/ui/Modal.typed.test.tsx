import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { hasUnsavedWork, useUnsavedWork } from "../../lib/unsavedWork";
import { ConfirmWordInput } from "./ConfirmWordInput";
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

it("a value the app filled in is not typed text, also after the person entered the field (leave-guard-r3 F1)", () => {
  const onClose = vi.fn();
  function Kits() {
    const [name, setName] = useState("");
    return <Modal open onClose={onClose} title="Kits"><button onClick={() => setName("Soldering kit")}>View</button>
      <input aria-label="Name" value={name} onChange={event => setName(event.target.value)} /></Modal>;
  }
  render(<Kits />);
  fireEvent.click(screen.getByRole("button", { name: "View" }));
  close.X();
  expect(ask()).toBeNull();
  expect(onClose).toHaveBeenCalledOnce();
  type("Name", "Soldering kit 2"); close.X();
  expect(ask()).toBeInTheDocument();
});

it("a form that reports by itself is asked, not watched: open after a save it asks nothing (leave-guard-r3 F1)", async () => {
  const onClose = vi.fn();
  function Rule() {
    const [saved, setSaved] = useState("12"); const [draft, setDraft] = useState("12");
    useUnsavedWork(draft !== saved);
    return <form data-unwatched=""><input aria-label="Cutoff" value={draft} onChange={event => setDraft(event.target.value)} />
      <button type="button" onClick={() => setSaved(draft)}>Save</button></form>;
  }
  render(<Modal open onClose={onClose} title="Rules"><Rule /></Modal>);
  type("Cutoff", "24"); close.X();
  expect(ask()).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(ask()).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  close.X();
  expect(ask()).toBeNull();
  expect(onClose).toHaveBeenCalledOnce();
});

it("a word typed only to confirm is no work (leave-guard-r3 F4)", () => {
  const onClose = vi.fn();
  render(<Modal open onClose={onClose} title="Delete space"><ConfirmWordInput aria-label="Type lab" /></Modal>);
  type("Type lab", "la"); close.Escape();
  expect(ask()).toBeNull();
  expect(onClose).toHaveBeenCalledOnce();
});

// leave-guard-r3 F1, F4: fewer questions must not mean none.
it("pasted text asks as typed text does, also in a field the app filled first", () => {
  render(<Modal open onClose={vi.fn()} title="Note"><textarea aria-label="Note text" defaultValue="From the app" /></Modal>);
  const field = screen.getByLabelText("Note text");
  fireEvent.focusIn(field); fireEvent.paste(field);
  fireEvent.input(field, { target: { value: "From the app and pasted" }, inputType: "insertFromPaste" });
  close.X();
  expect(ask()).toBeInTheDocument();
});

it("a form that reports by itself asks for typed, pasted, selected and ticked answers, and again for a change after a save", async () => {
  const onClose = vi.fn();
  const start = { cutoff: "12", mode: "instant", notify: false };
  function Rules() {
    const [saved, setSaved] = useState(start); const [draft, setDraft] = useState(start);
    useUnsavedWork(JSON.stringify(draft) !== JSON.stringify(saved));
    return <form data-unwatched=""><input aria-label="Cutoff" value={draft.cutoff} onChange={event => setDraft({ ...draft, cutoff: event.target.value })} />
      <select aria-label="Mode" value={draft.mode} onChange={event => setDraft({ ...draft, mode: event.target.value })}><option>instant</option><option>approve</option></select>
      <input type="checkbox" aria-label="Notify" checked={draft.notify} onChange={event => setDraft({ ...draft, notify: event.target.checked })} />
      <button type="button" onClick={() => setSaved(draft)}>Save</button></form>;
  }
  render(<Modal open onClose={onClose} title="Rules"><Rules /></Modal>);
  const changes = [() => type("Cutoff", "24"), () => fireEvent.input(screen.getByLabelText("Cutoff"), { target: { value: "2448" }, inputType: "insertFromPaste" }),
    () => type("Mode", "approve"), () => fireEvent.click(screen.getByLabelText("Notify")), () => type("Cutoff", "36")];
  for (const change of changes) {
    change(); close.X();
    expect(ask()).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    await waitFor(() => expect(ask()).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
  }
  expect(onClose).not.toHaveBeenCalled();
  close.X();
  expect(onClose).toHaveBeenCalledOnce();
});

it("a half-typed confirmation word does not hide real text beside it", () => {
  render(<Modal open onClose={vi.fn()} title="Delete space"><ConfirmWordInput aria-label="Type lab" /><textarea aria-label="Reason" /></Modal>);
  type("Type lab", "la"); type("Reason", "Moved away"); close.Escape();
  expect(ask()).toBeInTheDocument();
});
