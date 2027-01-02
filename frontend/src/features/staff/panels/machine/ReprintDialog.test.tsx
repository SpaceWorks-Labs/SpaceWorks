import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ReprintDialog } from "./ReprintDialog";

const open = (job: Parameters<typeof ReprintDialog>[0]["job"], onConfirm = vi.fn()) => render(
  <ReprintDialog job={job} title="Reprint" confirmLabel="Go" pending={false} error={null} onCancel={() => {}} onConfirm={onConfirm} />);

describe("ReprintDialog (decision 2232)", () => {
  it("asks for an unrecorded cause and says a member fault is charged", () => {
    const confirm = vi.fn();
    open({ status: "failed", prepay: true, fail_fault: "", reprint_covered: true }, confirm);
    expect(screen.getByText(/original payment covers/)).toBeVisible();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "member" } });
    expect(screen.getByText(/This reprint is new work/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(confirm).toHaveBeenCalledWith({ fault: "member" });
  });

  it("does not ask when a cause is recorded, and follows the server once money was offered back", () => {
    open({ status: "failed", prepay: true, fail_fault: "space", reprint_covered: false });
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.getByText(/charged once, when it completes/)).toBeVisible();
  });
});
