import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { BookingDecisionDialog } from "./BookingDecisionDialog";
import { ClosedNoticeSettings } from "./ClosedNoticeSettings";
import { endOfDayIn, HoldRequestDialog } from "./HoldRequestDialog";
import { KioskStationSettings } from "./KioskStationSettings";
import { renderStaffPanel, serverError } from "./staffPanelTestkit";

beforeEach(() => { staffRequest.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

it("F22: the closed notice says when it is loading, failed and saved", async () => {
  let fail = true;
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (fail) throw serverError();
    return init?.method === "PUT" ? JSON.parse(String(init.body)) : { public_closed_notice: "", public_reopens_on: null };
  });
  renderStaffPanel(<ClosedNoticeSettings makerspaceId={4} />);
  expect(screen.getByText("Loading the closed notice…")).toBeInTheDocument();
  const retry = await screen.findByRole("button", { name: "Retry" });
  fail = false;
  fireEvent.click(retry);
  fireEvent.change(await screen.findByLabelText("Notice"), { target: { value: "Back soon" } });
  fireEvent.click(screen.getByRole("button", { name: "Save banner" }));
  expect(await screen.findByText("Banner saved.")).toBeInTheDocument();
});

it("F22: a shown kiosk PIN leaves the screen after a minute", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { id: 9, name: "Desk", kind: "handover", enabled: true, public_token: "t", version: 1, station_url: null, pin: "12345678" } : { count: 0, results: [] });
  renderStaffPanel(<KioskStationSettings makerspace={{ id: 4 } as never} />);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Create station" }));
  expect(await screen.findByText("12345678")).toBeInTheDocument();
  act(() => { vi.advanceTimersByTime(60_000); });
  expect(screen.queryByText("12345678")).toBeNull();
});

it("F22: a hold ends at the end of the day in the space's zone and never in the past", async () => {
  expect(endOfDayIn("2030-01-15", "Asia/Kolkata")).toBe("2030-01-15T18:29:00.000Z");
  expect(endOfDayIn("2030-01-15", "America/New_York")).toBe("2030-01-16T04:59:00.000Z");
  renderStaffPanel(<HoldRequestDialog makerspaceId={4} requestId={1} applicant="Asha" onClose={vi.fn()} onDone={vi.fn()} />);
  fireEvent.change(screen.getByLabelText(/Why is it on hold/), { target: { value: "Waiting for papers" } });
  expect(screen.getByRole("button", { name: "Put on hold" })).toBeEnabled();
  fireEvent.change(screen.getByLabelText(/Resume on/), { target: { value: "2020-01-01" } });
  expect(screen.getByText("Choose today or a later date.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Put on hold" })).toBeDisabled();
});

it("F22: the missing-reason message belongs to the reason field", async () => {
  renderStaffPanel(<BookingDecisionDialog action="reject" bookerName="Asha" open pending={false} onCancel={vi.fn()} onConfirm={vi.fn()} />);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reject booking request" }));
  await waitFor(() => expect(screen.getByRole("textbox")).toHaveAccessibleDescription("Add a reason so the requester knows what to do next."));
});
