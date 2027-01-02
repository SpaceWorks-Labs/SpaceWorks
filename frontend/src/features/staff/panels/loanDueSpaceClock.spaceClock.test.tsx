/** Decision 2306: a loan's due time is set and shown on the SPACE's clock. Pacific/Chatham (+13:45 in summer, +12:45
 *  after the April clock change) is nobody's reader zone here, so the old reader-clock code differed. */
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../StaffListContext";
import { ReturnDueModal } from "./QueuesModals";
import { localDateTimeValue } from "./requestQueueDates";
import { ScannerActiveLoan } from "./ScannerActiveLoan";

const zone = "Pacific/Chatham";

it("opens the due time on the space's clock and saves what was typed there, across the clock change", () => {
  const onSubmit = vi.fn();
  render(<ReturnDueModal row={{ id: 7 } as never} open pending={false} error="" timeZone={zone} onClose={vi.fn()} onSubmit={onSubmit}
    defaultValue={localDateTimeValue("2026-12-19T12:30:00Z", zone)} />);
  const input = screen.getByLabelText(`Return due date and time (space time, ${zone})`);
  expect(input).toHaveValue("2026-12-20T02:15");
  fireEvent.change(input, { target: { value: "2027-04-05T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save due date" }));
  expect(onSubmit).toHaveBeenCalledWith({ returnDueAt: "2027-04-04T20:15:00.000Z" });
});

it("shows the scanned loan's due day on the space's calendar", () => {
  render(<MemoryRouter initialEntries={["/m/lab/admin/scanner"]}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>
      <ScannerActiveLoan loan={{ request_id: 41, borrower_display: "Ada", due_at: "2026-12-19T12:30:00Z" }} />
    </StaffListContext.Provider></MemoryRouter>);
  expect(screen.getByText("Request #41 · due Dec 20, 2026, GMT+13:45")).toBeVisible(); // named: space-clock-r2 F5
});
