import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MaintenanceSchedule } from "./maintenanceApi";
import { MaintenanceSchedules } from "./MaintenanceSchedules";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../../lib/api")), staffRequest }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const schedule = { id: 1, machine_id: 4, description: "Clean the optics", interval_days: 30, trigger: "days", anchor: "completion",
  next_due: "2026-12-01", is_active: true, blocks_use: false } as MaintenanceSchedule;

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });
afterEach(() => { vi.useRealTimers(); });

describe("maintenance schedule dates (UX-B P2)", () => {
  // The old default was UTC's date: a day behind just after local midnight east of UTC, a day ahead before it west of UTC.
  it.each([
    [new Date(2026, 11, 2, 0, 30), "2026-12-02"],
    [new Date(2026, 11, 1, 23, 30), "2026-12-01"],
  ])("defaults a new schedule's next due date to the local day at %s", (now, expected) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(now);
    wrap(<MaintenanceSchedules makerspaceId={1} machineId={4} schedules={[]} canEdit retired={false} onComplete={vi.fn()} />);
    expect(screen.getByLabelText(/Next due/)).toHaveValue(expected);
  });

  it("shows a schedule's due date as that calendar day", () => {
    wrap(<MaintenanceSchedules makerspaceId={1} machineId={4} schedules={[schedule]} canEdit={false} retired={false} onComplete={vi.fn()} />);
    expect(screen.getByText(/Every 30 days \(from completion\) · Dec 1, 2026/)).toBeInTheDocument();
  });
});
