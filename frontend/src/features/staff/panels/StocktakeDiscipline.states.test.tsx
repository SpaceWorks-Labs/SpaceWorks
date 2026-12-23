import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StocktakeDiscipline } from "./StocktakeDiscipline";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const schedule = { id: 4, name: "Cycle count", next_due: "2026-12-05T00:00:00Z", interval_days: 30, blind: false, is_active: true };
function serve(extra: (path: string, init?: RequestInit) => unknown = () => undefined) {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    const handled = extra(String(path), init);
    if (handled !== undefined) return handled;
    if (init?.method) return {};
    return path.endsWith("/stocktake-policy") ? { blind_default: false, variance_threshold: null } : { count: 1, results: [schedule] };
  });
}
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><StocktakeDiscipline makerspaceId={7} /></QueryClientProvider>);
  return { invalidate };
}
beforeEach(() => { staffRequest.mockReset(); });

it("policy changed: saves the blind default and refreshes the policy", async () => {
  serve();
  const { invalidate } = setup();
  const blind = (await screen.findAllByRole("checkbox", { name: "Blind counts by default" }))[0];
  fireEvent.click(blind);
  fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/stocktake-policy", { method: "PUT", body: JSON.stringify({ blind_default: true, variance_threshold: null }) }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["stocktake-policy", 7] }));
});

it("a refused policy save shows the server's reason", async () => {
  serve((_path, init) => { if (init?.method === "PUT") throw new Error("Only managers can change the policy."); });
  setup();
  fireEvent.click((await screen.findAllByRole("checkbox", { name: "Blind counts by default" }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Only managers can change the policy.")).toBeInTheDocument();
});

it("schedules a count with its interval and first due date, then refreshes the schedules", async () => {
  serve();
  const { invalidate } = setup();
  fireEvent.change(await screen.findByLabelText("First count due"), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Schedule count" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/stocktake-schedules", { method: "POST",
    body: JSON.stringify({ name: "Cycle count", interval_days: 30, next_due: "2026-12-20", blind: false }) }));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["stocktake-schedules", 7] }));
});

it("a refused schedule shows the reason", async () => {
  serve((_path, init) => { if (init?.method === "POST") throw new Error("Interval is too long."); });
  setup();
  fireEvent.change(await screen.findByLabelText("First count due"), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Schedule count" }));
  expect(await screen.findByText("Interval is too long.")).toBeInTheDocument();
});

it("an active schedule can be paused", async () => {
  serve();
  setup();
  fireEvent.click(await screen.findByRole("button", { name: "Pause schedule" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/stocktake-schedules/4", { method: "PATCH", body: JSON.stringify({ is_active: false }) }));
});

it("a paused schedule offers Enable schedule", async () => {
  serve(path => String(path).includes("/stocktake-schedules") ? { count: 1, results: [{ ...schedule, is_active: false }] } : undefined);
  setup();
  expect(await screen.findByRole("button", { name: "Enable schedule" })).toBeInTheDocument();
  expect(screen.getByText("Paused")).toBeInTheDocument();
});

it("empties the schedule form after saving, so a second press adds nothing (screens-02a F21)", async () => {
  serve();
  setup();
  fireEvent.change(await screen.findByLabelText("First count due"), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Schedule count" }));
  await waitFor(() => expect(screen.getByLabelText("First count due")).toHaveValue(""));
});
