import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BackupRestoreDialog } from "./BackupRestoreDialog";

const archives = [{ id: "a1", created_at: "2026-12-01T10:00:00Z" }] as never;
const show = (onRestore = vi.fn()) => {
  render(<BackupRestoreDialog archives={archives} pending={false} error={null} onCancel={vi.fn()} onRestore={onRestore} />);
  return onRestore;
};

it("P4-F6: typing the word the label asks for enables the restore", () => {
  const onRestore = show();
  const input = screen.getByLabelText("Type deployment to confirm");
  const start = screen.getByRole("button", { name: /Start restore/ });
  expect(start).toHaveAttribute("aria-disabled", "true");
  fireEvent.change(input, { target: { value: "deployment" } });
  expect(start).not.toHaveAttribute("aria-disabled", "true");
  fireEvent.click(start);
  expect(onRestore).toHaveBeenCalledWith("a1", "rollback_in_place");
});

it("P4-F6: in a translated locale the translated word shown on screen is the one that unlocks the restore", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "es", messages: {
    [generateMessageId("deployment", "Typed to confirm a deployment restore")]: "despliegue",
    [generateMessageId("Type {word} to confirm")]: "Escribe {word} para confirmar",
  } });
  try {
    show();
    const input = screen.getByLabelText("Escribe despliegue para confirmar");
    fireEvent.change(input, { target: { value: "despliegue" } });
    expect(screen.getByRole("button", { name: /Start restore/ })).not.toHaveAttribute("aria-disabled", "true");
  } finally {
    i18n.activate(locale);
  }
});
