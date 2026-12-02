import { render, screen, fireEvent, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";
import { expectNoA11yViolations } from "../../test/axe";

it("ConfirmDialog renders its contract and remains accessible", async () => {
  const click=vi.fn();
  const { container } = render(<ConfirmDialog open title="Delete item?" message="This permanently removes the item." confirmLabel="Delete item" tone="danger" onConfirm={click} onCancel={click} />);
  expect(screen.getByRole("button",{name:"Cancel"})).toHaveClass("desk-button");
  fireEvent.click(screen.getByRole("button",{name:"Delete item"}));
  fireEvent.keyDown(document,{key:"Escape"});
  expect(click).toHaveBeenCalledTimes(2);
  await expectNoA11yViolations(container);
});

describe("ConfirmDialog refusal slot (UX-B 1.0.0)", () => {
  it("shows a failed confirm's refusal inside the dialog, where the person is looking", async () => {
    const { apiError } = await import("../../lib/api/errors");
    render(<ConfirmDialog open title="Revoke QR?" message="The label stops working." onCancel={() => {}} onConfirm={() => {}}
      error={apiError(409, { detail: "This QR is attached to an issued loan." })} />);
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("alert")).toHaveTextContent("This QR is attached to an issued loan.");
    expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  });
});
