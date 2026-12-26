import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { MaintenanceTab } from "./MaintenanceTab";

// space-clock-r7 F1: with a year such as 20266 these buttons did nothing and said nothing.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

const schedule = { id: 1, machine_id: 4, description: "Clean the optics", interval_days: 30, trigger: "calendar", usage_hours: null, job_count: null, anchor: "calendar",
  next_due: "2026-12-01", is_active: true, overdue: false, blocks_use: false };
const tab = <MaintenanceTab makerspaceId={1} machineId={4} canEdit canOperate enabled retired={false} />;
beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (path.includes("downtime")) return { summary: { days: 30, uptime_percent: 100, periods: 0, mean_hours_to_repair: null }, periods: [] };
    const results = path.includes("maintenance/schedules") ? [schedule] : [];
    return { count: results.length, next: null, previous: null, results };
  });
});
const show = (tree: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);

async function refuses(form: HTMLElement, summary: RegExp, when: RegExp, button: string) {
  const inForm = within(form);
  fireEvent.change(inForm.getByLabelText(summary), { target: { value: "New belt" } });
  fireEvent.change(inForm.getByLabelText(when), { target: { value: "20266-12-20T10:00" } });
  expect(inForm.getByText("Enter a valid date")).toBeVisible();
  fireEvent.click(inForm.getByRole("button", { name: button }));
  await act(() => new Promise(done => setTimeout(done, 30)));
  expect(request.mock.calls.filter(([, init]) => init?.method && init.method !== "GET")).toEqual([]);
}

it("logging maintenance asks for a valid date and sends nothing", async () => {
  show(tab);
  await refuses(await screen.findByRole("region", { name: "Log maintenance" }), /^Summary/, /^Performed at/, "Log maintenance");
});

it("completing scheduled maintenance asks for a valid date and sends nothing", async () => {
  show(tab);
  fireEvent.click(await screen.findByRole("button", { name: /^Complete/ }));
  await refuses(await screen.findByRole("dialog"), /^Summary/, /^Performed at/, "Complete maintenance");
});
