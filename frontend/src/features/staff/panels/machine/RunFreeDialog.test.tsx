import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { RunFreeDialog } from "./RunFreeDialog";

describe("RunFreeDialog (decision 2277)", () => {
  it("needs a reason before the job can be run free", () => {
    const confirm = vi.fn();
    render(<RunFreeDialog jobTitle="Bracket" pending={false} error={null} onCancel={() => {}} onConfirm={confirm} />);
    const run = screen.getByRole("button", { name: "Run free" });
    expect(run).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: " Our fault " } });
    fireEvent.click(run);
    expect(confirm).toHaveBeenCalledWith({ free_reason: "Our fault" });
  });
});
