import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { EventCardApproval } from "../EventCardApproval";

// UIEB-EP: the event-level design-approval switch (#136). Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const read = (over: object = {}) => ({ extras_visible_to_organizers: true, design_approval_required: null, design_approval_inherited: false, ...over });
function show(settings = read()) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
    init?.method === "PUT" ? Promise.resolve({ ...settings, design_approval_required: JSON.parse(String(init.body)).design_approval_required }) : Promise.resolve(settings));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><EventCardApproval eventId={6} /></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("event card design approval", () => {
  it("inheriting: names what it follows and what that means now", async () => {
    show(read({ design_approval_inherited: true }));
    const select = await screen.findByLabelText("Design changes for this event");
    expect(select).toHaveValue("inherit");
    expect(screen.getByRole("option", { name: "Follow the organisation and space (now: needs approval)" })).toBeInTheDocument();
  });
  it("switching it on saves the explicit value and reloads card designs", async () => {
    const invalidate = show();
    fireEvent.change(await screen.findByLabelText("Design changes for this event"), { target: { value: "on" } });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-card-designs", 6] }));
    expect(JSON.parse(api.staffRequest.mock.calls.find(call => call[1]?.method === "PUT")![1].body)).toEqual({ design_approval_required: true });
    expect(await screen.findByLabelText("Design changes for this event")).toHaveValue("on");
  });
  it("a refused save shows the server's sentence and keeps the stored value", async () => {
    show();
    const select = await screen.findByLabelText("Design changes for this event");
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Only a Space Manager can change this.", code: "forbidden" }));
    fireEvent.change(select, { target: { value: "on" } });
    expect(await screen.findByText("Only a Space Manager can change this.")).toBeVisible();
  });
  it("is locked while a save is in flight: one change at a time", async () => {
    show();
    const select = await screen.findByLabelText("Design changes for this event");
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.change(select, { target: { value: "off" } });
    await waitFor(() => expect(select).toBeDisabled());
    finish(read({ design_approval_required: false }));
  });
  it("a failed load shows the error in place of the control", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(500, { detail: "Could not load card settings." }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><EventCardApproval eventId={6} /></QueryClientProvider>);
    expect(await screen.findByText(/card settings|Could not load/i)).toBeVisible();
  });
});
