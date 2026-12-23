import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { PlanAssignDialog } from "./PlanAssignDialog";
import type { HealthCard } from "./spacesApi";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), staffRequest: vi.fn(),
}));

it("distinguishes an unreadable assignment from a space with no plan", async () => {
  const error = new StructuredApiError(503, { code: "storage_unavailable" });
  let unavailable = true;
  vi.mocked(staffRequest).mockImplementation(async path => {
    if (path === "/admin/platform/hosting-plans") return [{ id: 9, name: "Standard", is_active: true }];
    if (unavailable) throw error;
    return null;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <PlanAssignDialog card={{ id: 7, name: "Workshop" } as HealthCard} onClose={vi.fn()} />
  </QueryClientProvider>);
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the current plan. Try again.");
  expect(client.getQueryState(["platform-space-plan", 7])?.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(screen.queryByText("No plan assigned: the fair-use defaults apply.")).toBeNull();
  expect(screen.getByRole("combobox", { name: "Plan" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Save plan" })).toBeDisabled();
  unavailable = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No plan assigned: the fair-use defaults apply.")).toBeVisible();
  fireEvent.change(screen.getByRole("combobox", { name: "Plan" }), { target: { value: "9" } });
  expect(screen.getByRole("button", { name: "Save plan" })).toBeEnabled();
});

it("never re-sends the plan a space already has, because that would restart its trial (screens-04 F1)", async () => {
  const plan = { id: 9, name: "Standard", is_active: true, trial_days: 14 };
  vi.mocked(staffRequest).mockReset().mockImplementation(async (path, init) => {
    if (init?.method) return {};
    return path === "/admin/platform/hosting-plans" ? [plan, { ...plan, id: 10, name: "Large" }] : { makerspace_id: 7, plan, trial_ends_at: null, trial_expired: false };
  });
  const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, init]) => init?.method);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PlanAssignDialog card={{ id: 7, name: "Workshop" } as HealthCard} onClose={vi.fn()} />
  </QueryClientProvider>);
  await screen.findByRole("option", { name: "Large" });
  const select = screen.getByRole("combobox", { name: "Plan" });
  await waitFor(() => expect(select).toHaveValue("9"));
  const save = screen.getByRole("button", { name: "Save plan" });
  expect(save).toBeDisabled();
  expect(save).toHaveAccessibleDescription("Nothing has changed yet. Choose another plan or type a trial length.");
  fireEvent.submit(select.closest("form")!);
  expect(writes()).toHaveLength(0);
  fireEvent.change(select, { target: { value: "10" } });
  expect(save).toBeEnabled();
  fireEvent.change(select, { target: { value: "9" } });
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "0" } });
  fireEvent.click(save);
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(JSON.parse(String(writes()[0][1]?.body))).toEqual({ plan_id: 9, trial_days: 0 });
});
