import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { NoteDialog } from "../NoteDialog";

// UI-EDIT-B (decision 1121): a decision with a typed note (reject a claim, note a dispute) keeps the note on a refusal,
// shows the refusal inside the dialog, and cannot be sent twice while in flight.
describe("NoteDialog", () => {
  it("guards a double submit while pending", () => {
    const confirm = vi.fn();
    render(<NoteDialog title="Not received" label="Why" confirmLabel="Mark not received" pending onConfirm={confirm} onClose={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Mark not received" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    expect(confirm).not.toHaveBeenCalled();
  });

  it("shows a refusal in the dialog and keeps the typed note", () => {
    const { rerender } = render(<NoteDialog title="Not received" label="Why" confirmLabel="Mark not received" onConfirm={vi.fn()} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Nothing arrived" } });
    rerender(<NoteDialog title="Not received" label="Why" confirmLabel="Mark not received" error="This claim was already decided." onConfirm={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("This claim was already decided.");
    expect(screen.getByRole("textbox")).toHaveValue("Nothing arrived");
  });
});
