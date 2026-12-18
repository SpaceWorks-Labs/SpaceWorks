import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useIncidentChange, type IncidentAction } from "./api";
import { IncidentFollowUps } from "./IncidentFollowUps";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const action = (due_date: string): IncidentAction => ({ id: 1, description: "Replace the guard", assignee: null, assignee_name: "",
  due_date, done_at: null, created_at: "2026-11-20T10:00:00Z" });

function Harness({ actions }: { actions: IncidentAction[] }) {
  const change = useIncidentChange(7);
  return <IncidentFollowUps incidentId={7} actions={actions} add={change.addAction} toggle={change.toggleAction} />;
}
const show = (actions: IncidentAction[]) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <Harness actions={actions} /></QueryClientProvider>);

beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ results: [] }); vi.useFakeTimers({ toFake: ["Date"] }); });
afterEach(() => { vi.useRealTimers(); });

// "Overdue" compares the due day with today on this device's clock. The old UTC "today" was a day behind
// just after local midnight east of UTC, and a day ahead just before it west of UTC (UX-B P2).
describe("incident follow-ups judge overdue on the local day", () => {
  it("flags an action due yesterday just after local midnight", () => {
    vi.setSystemTime(new Date(2026, 11, 2, 0, 30));
    show([action("2026-12-01")]);
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Due Dec 1, 2026")).toBeInTheDocument();
  });

  it("does not flag an action due today just before local midnight", () => {
    vi.setSystemTime(new Date(2026, 11, 1, 23, 30));
    show([action("2026-12-01")]);
    expect(screen.queryByText("Overdue")).toBeNull();
  });
});
