import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { EventMachineUsePanel } from "../EventMachineUsePanel";
import type { MachineUse } from "../api";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const path = "/admin/makerspace/1/events/7/machine-use";
const key = ["event-machine-use", 1, 7];
const use: MachineUse = {
  can_decide_costs: true,
  rows: [{ link_id: 3, kind: "request", subject_id: 9, title: "Faire signage", machine_type: "Laser", person: "Asha",
    minutes: 40, consumables: [], source: "requester", created_at: "2026-11-01T10:00:00Z",
    charge: { amount: "50.00", currency: "INR", status: "pending" }, cost_decision: null }],
  totals: { sessions: 0, requests: 1, minutes: 40, consumables: [], charged: { INR: "50.00" }, approved_to_event: {} },
};
beforeEach(() => { request.mockReset().mockResolvedValue(use); });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}><EventMachineUsePanel makerspaceId={1} eventId={7} /></QueryClientProvider>), client, invalidate };
}

it("sends one approval on a double click, reloads the record, then withdraws it", async () => {
  const { invalidate } = show();
  const button = await screen.findByRole("button", { name: "Approve charging the event" });
  let finish!: (value: undefined) => void;
  request.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce({ ...use, rows: [{ ...use.rows[0], cost_decision: "approved" }] });
  act(() => { fireEvent.click(button); fireEvent.click(button); });
  await waitFor(() => expect(button).toBeDisabled());
  expect(request.mock.calls.filter(([url]) => url.endsWith("/cost"))).toEqual([
    [`${path}/3/cost`, { method: "POST", body: JSON.stringify({ decision: "approved" }) }],
  ]);
  finish(undefined);
  const withdraw = await screen.findByRole("button", { name: "Withdraw approval" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(screen.getByText("50.00 INR · pending")).toBeVisible();
  await waitFor(() => expect(withdraw).toBeEnabled());
  request.mockResolvedValueOnce(undefined);
  fireEvent.click(withdraw);
  expect(await screen.findByRole("button", { name: "Approve charging the event" })).toBeVisible();
  expect(request).toHaveBeenCalledWith(`${path}/3/cost`, { method: "POST", body: JSON.stringify({ decision: "withdrawn" }) });
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "machines is turned off for this makerspace.", "machines is turned off for this makerspace."],
  [400, "event_finance_off", "Event charges are not tracked in this makerspace.", "Event charges are not tracked in this makerspace."],
] as const)("explains a %s %s decision response without changing the record", async (status, code, detail, message) => {
  const { client, invalidate } = show();
  const button = await screen.findByRole("button", { name: "Approve charging the event" });
  request.mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  fireEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toBe(message);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(invalidate).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(screen.queryByText("Approved to charge to the event")).not.toBeInTheDocument();
});

it("retries one failed event cost decision with the same request after a 503", async () => {
  const { client } = show();
  const button = await screen.findByRole("button", { name: "Approve charging the event" });
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Unavailable." }));
  fireEvent.click(button);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Couldn't record that decision. Try again.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  request.mockResolvedValueOnce(undefined).mockResolvedValueOnce({ ...use, rows: [{ ...use.rows[0], cost_decision: "approved" }] });
  fireEvent.click(retry);
  expect(await screen.findByText("Approved to charge to the event")).toBeVisible();
  const write = [`${path}/3/cost`, { method: "POST", body: JSON.stringify({ decision: "approved" }) }];
  expect(request.mock.calls.filter(([url]) => url.endsWith("/cost"))).toEqual([write, write]);
});

it("lists use without any action on an uncharged row", async () => {
  request.mockResolvedValue({ ...use, rows: [{ ...use.rows[0], charge: null }] });
  show();
  expect(await screen.findByText("No charge")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve charging the event" })).not.toBeInTheDocument();
});

it("renders the empty state without a decision control", async () => {
  request.mockResolvedValue({ ...use, rows: [] });
  show();
  expect(await screen.findByText("Nothing has been logged for this event yet. Members can pick it when they start a machine session or request a job.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Approve charging the event" })).not.toBeInTheDocument();
});

it.each([[403, "permission_denied"], [404, "module_disabled"]] as const)("hides machine use for a %s %s read refusal", async (status, code) => {
  request.mockRejectedValue(new StructuredApiError(status, { code }));
  const { client } = show();
  await waitFor(() => expect(client.getQueryState(key)?.error).toMatchObject({ status, code }));
  expect(screen.queryByRole("heading", { name: "Machine use" })).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
