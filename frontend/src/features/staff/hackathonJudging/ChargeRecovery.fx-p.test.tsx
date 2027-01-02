import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DepositsPanel } from "./DepositsPanel";
import { TeamChargesPanel } from "./TeamChargesPanel";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const scope = { eventId: 2, makerspaceId: 1, actorId: 3, context: "person" };

it("submits a close action for a disbanded team's outstanding charge", async () => {
  api.staffRequest.mockReset();
  api.staffRequest.mockResolvedValue({ results: [
    { team_id: 9, team_name: "Former team", leader_id: 10, amount: "25.00", currency: "inr", required_action: "close" },
  ] });
  render(<QueryClientProvider client={new QueryClient()}><TeamChargesPanel scope={scope} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Close charge" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Close charge" }));
  await waitFor(() => {
    const call = api.staffRequest.mock.calls.find(([url, init]) => url.endsWith("/team-charges/9/raise/") && init?.method === "POST");
    expect(call).toBeDefined();
    expect(JSON.parse(call?.[1].body)).toMatchObject({ action: "close", expected_version: 0 });
  });
});

it("lets staff confirm a retry after settlement left unfinished deposits", async () => {
  const summary = { event_id: 2, amount: "25.00", requires_submission: false,
    settled_at: "2026-11-20T10:00:00Z", event_ended: true, rows: [], retry_count: 1 };
  api.staffRequest.mockReset();
  api.staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return { ...summary, retry_count: 0 };
    return path.endsWith("deposits/") ? summary : { version: 5, currency: "inr" };
  });
  render(<QueryClientProvider client={new QueryClient()}><DepositsPanel scope={scope} /></QueryClientProvider>);
  expect(await screen.findByText("Some deposits still need to be closed.")).toHaveAttribute("role", "status");
  fireEvent.click(screen.getByRole("button", { name: "Retry unfinished deposits" }));
  const dialog = await screen.findByRole("dialog", { name: "Retry the unfinished deposit closures?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry unfinished deposits" }));
  await waitFor(() => {
    const call = api.staffRequest.mock.calls.find(([url, init]) => url.endsWith("/deposits/settle/") && init?.method === "POST");
    expect(call).toBeDefined();
    expect(JSON.parse(call?.[1].body)).toMatchObject({ expected_version: 5 });
  });
});
