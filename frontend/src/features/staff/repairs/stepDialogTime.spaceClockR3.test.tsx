/** space-clock-r3 F6: a repair step's time field, when a step has one, is typed on the space's clock. */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../StaffListContext";
import { StepDialog } from "./StepDialog";

it("sends a typed step time as the space's moment", async () => {
  const onSubmit = vi.fn();
  render(<StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: "Pacific/Chatham" } }}>
    <StepDialog title="Step" submitLabel="Save step" makerspaceId={2} pending={false} onSubmit={onSubmit} onClose={vi.fn()}
      fields={[{ name: "at", label: "When", kind: "datetime" }]} /></StaffListContext.Provider>);
  fireEvent.change(screen.getByLabelText("When"), { target: { value: "2026-12-20T02:15" } });
  fireEvent.click(screen.getByRole("button", { name: "Save step" }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ at: "2026-12-19T12:30:00.000Z" })));
});

it.each([["datetime", "20266-12-20T02:15"], ["date", "20266-12-20"]] as const)("keeps the step open when its %s is no date (space-clock-r6 F1)", async (kind, value) => {
  const onSubmit = vi.fn();
  render(<StepDialog title="Step" submitLabel="Save step" makerspaceId={2} pending={false} onSubmit={onSubmit} onClose={vi.fn()}
    fields={[{ name: "at", label: "When", kind }]} />);
  fireEvent.change(screen.getByLabelText("When"), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Save step" }));
  expect(await screen.findByText("Enter a valid date")).toBeVisible();
  expect(onSubmit).not.toHaveBeenCalled();
});
