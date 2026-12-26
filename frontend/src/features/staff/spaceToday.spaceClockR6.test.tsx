/** space-clock-r6 F2: "today" on these screens is the space's day, the day the server's reminders use.
 *  2026-12-20T11:00Z is still 20 December for a reader in UTC and already 21 December in Pacific/Chatham (+13:45). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { useIncidentChange, type IncidentAction } from "../incidents/api";
import { IncidentFollowUps } from "../incidents/IncidentFollowUps";
import { today } from "./hackathonJudging/hackmoneyApi";
import { dashboardHref } from "./panels/dashboardLinks";
import { MaintenanceSchedules } from "./panels/machine/MaintenanceSchedules";
import { scheduleBody } from "./panels/machine/typeWizard/StepMaintenance";
import { SponsorPerks } from "./sponsors/SponsorPerks";
import { StaffListContext } from "./StaffListContext";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const zone = "Pacific/Chatham";
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 4, timezone: zone } }}>{node}</StaffListContext.Provider>
</QueryClientProvider>);

beforeEach(() => { vi.stubEnv("TZ", "UTC"); vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-20T11:00:00Z")); staffRequest.mockReset(); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllEnvs(); });

function FollowUps({ actions }: { actions: IncidentAction[] }) {
  const change = useIncidentChange(7);
  return <IncidentFollowUps incidentId={7} actions={actions} add={change.addAction} toggle={change.toggleAction} />;
}

it("calls a follow-up due 20 December overdue once it is the 21st in the space", () => {
  staffRequest.mockResolvedValue({ results: [] });
  wrap(<FollowUps actions={[{ id: 1, description: "Replace the guard", assignee: null, assignee_name: "", due_date: "2026-12-20",
    done_at: null, created_at: "2026-11-20T10:00:00Z" }]} />);
  expect(screen.getByText("Overdue")).toBeInTheDocument();
});

it("calls a sponsor perk due 20 December overdue", async () => {
  staffRequest.mockResolvedValue([{ id: 1, sponsor: 2, description: "Logo on the banner", due_on: "2026-12-20", fulfilled_at: null, fulfilled_by_name: "" }]);
  wrap(<SponsorPerks makerspaceId={4} sponsorId={2} canRecord />);
  expect(await screen.findByText("Overdue since Dec 20, 2026")).toBeInTheDocument();
});

it("starts a new maintenance schedule on the space's day", () => {
  staffRequest.mockResolvedValue({});
  wrap(<MaintenanceSchedules makerspaceId={4} machineId={4} schedules={[]} canEdit retired={false} onComplete={vi.fn()} />);
  expect(screen.getByLabelText(/Next due/)).toHaveValue("2026-12-21");
});

it("counts the wizard's first due day, the warranty window and a payout's day from the space's day", () => {
  expect(scheduleBody({ title: "Oil", trigger: "days", interval: 10 } as never, new Date(), zone).next_due).toBe("2026-12-31");
  expect(dashboardHref("warranty_expiring", "forge", false, false, new Date(), zone)).toContain("expires_before=2027-01-20");
  expect(today(zone)).toBe("2026-12-21");
});
