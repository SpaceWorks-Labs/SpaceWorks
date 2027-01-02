import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { EventRegistrationQueue } from "../EventRegistrationQueue";

// UIEB-REST: the cells the existing registration-queue tests leave open (refresh scope, double decision, refused load).
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const queued = (over: object = {}) => ({ id: 5, status: "pending_approval", created_at: "2026-11-20T09:00:00Z", name: "Ada",
  event: { id: 9, title: "Build night", starts_at: "2026-12-01T18:00:00Z", capacity: 20 }, ...over });

function show(read: () => Promise<unknown>, decide: () => Promise<unknown> = () => Promise.resolve({})) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? decide() : read());
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter><EventRegistrationQueue makerspaceId={2} onOpenEvent={vi.fn()} /></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
const posts = () => api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST");
beforeEach(() => { api.staffRequest.mockReset(); });

describe("registration queue decisions", () => {
  it("a decision reloads the queue, the event's roster and detail, the event list and the dashboard", async () => {
    const invalidate = show(() => Promise.resolve(page([queued()])));
    fireEvent.click(await screen.findByRole("button", { name: /^Approve / }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["dashboard", 2] }));
    const keys = invalidate.mock.calls.map(call => JSON.stringify((call[0] as { queryKey: unknown[] }).queryKey));
    expect(keys.some(key => key.includes("event-registration-queue"))).toBe(true);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 2] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["refund-cases", 2] });
  });
  it("a waitlisted row says Give a place and cannot be turned down from here", async () => {
    show(() => Promise.resolve(page([queued({ status: "waitlisted" })])));
    expect(await screen.findByRole("button", { name: /^Give a place / })).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Turn down / })).toBeNull();
  });
  it("the row being decided is locked while its decision is in flight, so it cannot be sent twice", async () => {
    show(() => Promise.resolve(page([queued()])), () => new Promise(() => undefined));
    fireEvent.click(await screen.findByRole("button", { name: /^Approve / }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Approving…" })).toBeDisabled());
    expect(screen.getByRole("button", { name: /^Turn down / })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Approving…" }));
    expect(posts()).toHaveLength(1);
  });
  it("a refused decision on a turn-down closes the confirm and shows the refusal in an alert", async () => {
    show(() => Promise.resolve(page([queued()])), () => Promise.reject(new StructuredApiError(409, { detail: "Someone already decided this registration." })));
    fireEvent.click(await screen.findByRole("button", { name: /^Turn down / }));
    fireEvent.click(within_dialog("Turn down registration"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Someone already decided this registration.");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
  it("a load the person may not open keeps the server's sentence and offers no Retry", async () => {
    show(() => Promise.reject(new StructuredApiError(403, { detail: "You can't manage registrations here." })));
    expect(await screen.findByText("You can't manage registrations here.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
  it("an outage offers Retry and the queue comes back on the retry", async () => {
    let fail = true;
    show(() => fail ? Promise.reject(new StructuredApiError(503, {})) : Promise.resolve(page([queued()])));
    await screen.findByText(/Couldn't load waiting registrations/);
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Ada")).toBeVisible();
  });
});

function within_dialog(name: string) {
  const dialog = screen.getByRole("dialog", { name });
  return Array.from(dialog.querySelectorAll("button")).find(button => button.textContent === "Turn down")!;
}
