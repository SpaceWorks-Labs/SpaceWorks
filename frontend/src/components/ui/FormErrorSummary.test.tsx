import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fieldErrors, StructuredApiError } from "../../lib/api/errors";
import { Field } from "./Field";
import { FormErrorSummary } from "./FormErrorSummary";

const fields = { name: { id: "f-name", label: "Name" }, email: { id: "f-email", label: "Email" } };

function Form({ error }: { error: unknown }) {
  const errors = fieldErrors(error);
  return <form>
    <FormErrorSummary error={error} fields={fields} />
    <Field label="Name" error={errors.name}><input id="f-name" /></Field>
    <Field label="Email" error={errors.email}><input id="f-email" /></Field>
  </form>;
}

describe("UX-PRO S1: field errors", () => {
  it("maps a DRF validation body to its fields and skips the refusal keys", () => {
    const error = new StructuredApiError(400, { name: ["This field is required."], items: [{ qty: ["Too many."] }], code: "invalid", detail: "x" });
    expect(fieldErrors(error)).toEqual({ name: "This field is required.", items: "Too many." });
    expect(fieldErrors(new StructuredApiError(500, { name: ["x"] }))).toEqual({});
    expect(fieldErrors(new Error("offline"))).toEqual({});
  });

  it("shows each error under its field and focuses a summary that links to them", () => {
    render(<Form error={new StructuredApiError(400, { name: ["Enter a name."], email: ["Enter a valid email address."], non_field_errors: ["Try again."] })} />);
    const name = screen.getByRole("textbox", { name: "Name" });
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAccessibleDescription("Enter a name.");
    const summary = screen.getByText("Check the highlighted fields").parentElement!;
    expect(summary).toHaveFocus();
    expect(summary).toHaveTextContent("Try again.");
    fireEvent.click(screen.getByRole("link", { name: "Email: Enter a valid email address." }));
    expect(screen.getByRole("textbox", { name: "Email" })).toHaveFocus();
  });

  it("focuses the field itself when it is the only error, and renders nothing for a non-field failure", () => {
    const view = render(<Form error={new StructuredApiError(400, { email: ["Enter a valid email address."] })} />);
    expect(screen.queryByText("Check the highlighted fields")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Email" })).toHaveFocus();
    view.rerender(<Form error={new StructuredApiError(503, { detail: "Down" })} />);
    expect(screen.queryByText("Check the highlighted fields")).toBeNull();
  });

  it("moves focus only once per failed submit, not on every render", () => {
    function Typing() {
      const [error] = useState(() => new StructuredApiError(400, { name: ["Enter a name."], email: ["Bad."] }));
      const [, setText] = useState("");
      return <><FormErrorSummary error={error} fields={fields} /><input aria-label="Other" onChange={event => setText(event.target.value)} />
        <input id="f-name" /><input id="f-email" /></>;
    }
    render(<Typing />);
    const other = screen.getByRole("textbox", { name: "Other" });
    other.focus();
    fireEvent.change(other, { target: { value: "a" } });
    expect(other).toHaveFocus();
  });

  it("marks an optional field in its label (UX-8.2)", () => {
    render(<Field label="Phone" optional><input /></Field>);
    expect(screen.getByRole("textbox", { name: "Phone (optional)" })).toBeInTheDocument();
  });
});
