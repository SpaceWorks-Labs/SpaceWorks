import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { KioskReplayDetail } from "./KioskReplayDetail";
import { KioskReplayResolution } from "./KioskReplayResolution";
import type { RecoveryReplay } from "./useKioskReplays";

const row = {
  id: "r", makerspace_id: 1, failure_code: "return_recorded_meanwhile", failure_detail: "d", resolution_code: null,
  completed_at: "2027-01-01T10:00:00Z", retained_until: "2027-01-02T10:00:00Z", operation_kind: "reviewed_return",
  recovery_request_id: 7, recovery_loan_id: null, station_name: "Desk", operator_display: "Asha",
  recorded_meanwhile: [{ recorded_at: "2027-01-01T09:00:00Z", quantity: 2, recorded_by: "A colleague" }],
} as unknown as RecoveryReplay;

it("shows what was recorded meanwhile and offers both decisions", () => {
  render(<QueryClientProvider client={new QueryClient()}><KioskReplayDetail row={row} /><KioskReplayResolution row={row} /></QueryClientProvider>);
  expect(screen.getByRole("list", { name: "Recorded while this was waiting" })).toHaveTextContent("2 items, recorded by A colleague");
  expect(screen.getByRole("button", { name: "Already entered" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "It is another part" })).toBeEnabled();
});
