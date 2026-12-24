import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { HeldMaterialNote } from "./HeldMaterialNote";

describe("HeldMaterialNote", () => {
  it("says why the report waits and waives only on an explicit press", () => {
    const waive = vi.fn();
    render(<HeldMaterialNote disabled={false} onWaive={waive} />);
    expect(screen.getByText(/nobody has recorded/)).toBeVisible();
    expect(waive).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Apply without charging for it" }));
    expect(waive).toHaveBeenCalledOnce();
  });
});
