import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";
import { Modal } from "./Modal";

it("ignores Escape and the close button while busy (UX-PRO S3)", () => {
  const close = vi.fn();
  render(<Modal open busy onClose={close} title="Saving"><input aria-label="Name" /></Modal>);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("button", { name: "Close dialog" })).toBeDisabled();
  expect(close).not.toHaveBeenCalled();
});

it("asks before discarding a dirty form, and keeps it on Keep editing (UX-PRO S3)", async () => {
  const close = vi.fn();
  render(<Modal open onClose={close} title="Edit item" confirmDiscard="Your changes to this item are lost."><input aria-label="Name" /></Modal>);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  const ask = screen.getByRole("dialog", { name: "Discard changes?" });
  expect(ask).toHaveAccessibleDescription("Your changes to this item are lost.");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Discard changes?" })).toBeNull());
  expect(close).not.toHaveBeenCalled();
  fireEvent.click(screen.getAllByRole("button", { name: "Close dialog" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(close).toHaveBeenCalledOnce();
});

it("reads a confirmation's consequence with its title (UX-PRO S4)", () => {
  render(<ConfirmDialog open tone="danger" title="Revoke Priya's certificate?" message="It stops verifying immediately." onConfirm={vi.fn()} onCancel={vi.fn()} />);
  expect(screen.getByRole("dialog", { name: "Revoke Priya's certificate?" })).toHaveAccessibleDescription("It stops verifying immediately.");
});
