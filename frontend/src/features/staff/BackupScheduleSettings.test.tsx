import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BackupScheduleSettings } from "./BackupScheduleSettings";

const data = { automatic_backups_enabled: true, retention_days: 30, daily_keep_days: 7, weekly_keep_weeks: 4, last_success_at: null, last_error: "" } as never;

it("P4-F12: clearing the retention days keeps the box empty, shows an error and refuses to save", () => {
  const onSave = vi.fn();
  render(<BackupScheduleSettings data={data} pending={false} onSave={onSave} />);
  const box = screen.getByLabelText("On-demand archive retention (days)") as HTMLInputElement;
  fireEvent.change(box, { target: { value: "" } });
  expect(box.value).toBe("");
  expect(box).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  const save = screen.getByRole("button", { name: /^Save/ });
  fireEvent.click(save);
  expect(onSave).not.toHaveBeenCalled();
  fireEvent.change(box, { target: { value: "7" } });
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  expect(onSave).toHaveBeenCalledWith({ retention_days: 7 }, expect.any(Function));
});
