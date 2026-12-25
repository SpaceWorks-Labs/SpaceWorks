// backend-B09-r6 F2 and F4: a schedule that cannot run says why, and a file that is not offered says why.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { ReportSchedules } from "./ReportSchedules";
import * as api from "./reportSchedulesApi";

const paused = {
  id: 5, makerspace: 7, report_key: "most-lent", filters: {}, grain: "", format: "csv", cadence: "daily",
  next_run_at: "2026-01-01T00:00:00Z", last_run_at: null, is_active: true, destination: null,
  recipient_emails: ["old@example.test", "auditor@example.test"],
  created_by: 1, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
  blocked_reason: "creator_not_space_staff", can_take_over: true, holds_names: true,
  recipient_roles: ["treasurer"], take_over_drops: ["old@example.test"],
  last_delivery: { id: 2, status: "sent", error: "", created_at: "2026-01-01T00:00:00Z", expires_at: null,
    download_url: null, download_withheld: "built_with_other_access" },
};

vi.mock("../../../lib/usePaginatedQuery", () => ({
  usePaginatedQuery: () => ({ data: {}, results: [paused], count: 1, page: 1, totalPages: 1, pageSize: 24,
    setPage: () => {}, isLoading: false, isError: false }),
}));

beforeEach(() => {
  vi.spyOn(api, "listChatDestinations").mockResolvedValue([]);
});

it("shows the schedule as paused with its reason, explains the missing file and lets a manager take over", async () => {
  const takeOver = vi.spyOn(api, "takeOverSchedule").mockResolvedValue(paused as api.ReportSchedule);
  render(<QueryClientProvider client={new QueryClient()}><ReportSchedules makerspaceId={7} reports={[]} /></QueryClientProvider>);
  expect(screen.getByText("Paused")).toBeInTheDocument();
  expect(screen.getByText(/its owner is not staff of this space/)).toBeInTheDocument();
  expect(screen.getByText(/built with other access than yours/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Take over" }));
  const boxes = screen.getAllByRole("checkbox");
  expect(boxes.map((box) => (box as HTMLInputElement).checked)).toEqual([false, false]);
  expect(screen.queryByRole("checkbox", { name: "old@example.test" })).toBeNull();
  expect(takeOver).not.toHaveBeenCalled(); // nothing is sent before the dialog is confirmed
  fireEvent.click(screen.getByRole("checkbox", { name: "auditor@example.test" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Take over" }));
  await waitFor(() => expect(takeOver).toHaveBeenCalledWith(5, {
    recipient_emails: ["auditor@example.test"], recipient_roles: [], recipient_actions: [], destination: null }));
});
