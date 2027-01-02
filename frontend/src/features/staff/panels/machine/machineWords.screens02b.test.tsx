import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StepIntake } from "./typeWizard/StepsNotes";
import { baseSpec, context } from "./typeWizard/test/stepTestKit";
import { UsageTab } from "./UsageTab";
import { WorkOrderDetail } from "./workOrders/WorkOrderDetail";
import type { WorkOrder } from "./workOrders/workOrdersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

// screens-02b F22: code words and joined halves of sentences.
it("words where a usage row came from", async () => {
  staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 1, hours: "2", note: "", source: "typed_manual", logged_by_username: "ravi", created_at: "2026-12-01T10:00:00Z" }] });
  wrap(<UsageTab machineId={3} makerspaceId={1} canOperate={false} />);
  expect(await screen.findByText(/Logged from the service queue/)).toBeVisible();
  expect(screen.queryByText(/typed_manual/)).toBeNull();
});

it("words a work order's priority and its log entry", () => {
  const order = { id: 1, subject_type: "machine", subject_id: 2, subject_label: "Laser", title: "Lens", description: "", priority: "high", status: "done", takes_machine_down: true, due_on: null, assignee_id: null,
    resolution: "", schedule_id: null, log_id: 12, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:00:00Z", started_at: null, closed_at: null, my_moves: null, space_currency: "USD" } satisfies WorkOrder;
  wrap(<WorkOrderDetail order={order} state={{ status: "ready" }} onBack={vi.fn()} />);
  expect(screen.getByText("Priority: High")).toBeVisible();
  expect(screen.getByText("Logged as entry #12")).toBeVisible();
});

it("words a question's type", () => {
  wrap(<StepIntake ctx={context({ enabledFeatures: [], machineServiceEnabled: false, spec: { ...baseSpec, intake_fields: [{ key: "size", label: "Size", type: "integer", required: true }] } as never })} />);
  expect(screen.getByText("Whole number, required")).toBeVisible();
});
