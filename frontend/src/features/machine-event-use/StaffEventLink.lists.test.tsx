import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventMachineUsePanel } from "./EventMachineUsePanel";
import { StaffEventLink } from "./StaffEventLink";
import type { MachineEventLink, MachineUse } from "./api";

// UX-B 1.0.0 open P2 (stale lists): changing the event a session/job/booking is logged for refreshes the lists
// that show that link, not only the editor's own cache.
const api = vi.hoisted(() => ({ fetchLink: vi.fn(), saveLink: vi.fn(), fetchEventUse: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), ...api }));

const faire = { id: 7, title: "Maker faire", starts_at: "2026-12-01T10:00:00Z", ends_at: null };
const link = (over: Partial<MachineEventLink> = {}): MachineEventLink => ({ event: null, source: "", locked: false, options: [faire], ...over });
const none: MachineUse = { can_decide_costs: false, rows: [], totals: { sessions: 0, requests: 0, minutes: 0, consumables: [], charged: {}, approved_to_event: {} } };
const logged: MachineUse = { ...none, totals: { ...none.totals, sessions: 1, minutes: 30 }, rows: [{
  link_id: 3, kind: "session", subject_id: 5, title: "Bracket cut", machine_type: "Laser", person: "Asha", minutes: 30,
  consumables: [], source: "staff", created_at: "2026-11-01T10:00:00Z", charge: null, cost_decision: null }] };

function mount(kind: "session" | "request" | "booking" = "session") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <StaffEventLink makerspaceId={1} kind={kind} id={5} />
    <EventMachineUsePanel makerspaceId={1} eventId={7} />
  </QueryClientProvider>);
  return { invalidate };
}

beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); });

describe("staff event link refreshes the lists that show it", () => {
  it("shows the session on the event's machine-use section after it is logged there", async () => {
    api.fetchLink.mockResolvedValue(link());
    api.saveLink.mockResolvedValue(link({ event: faire }));
    api.fetchEventUse.mockResolvedValueOnce(none).mockResolvedValue(logged);
    const { invalidate } = mount();
    expect(await screen.findByText(/Nothing has been logged for this event yet/)).toBeVisible();
    fireEvent.change(await screen.findByLabelText("Logged for event"), { target: { value: "7" } });
    await waitFor(() => expect(api.saveLink).toHaveBeenCalledWith(1, "session", 5, 7));
    expect(await screen.findByText("Bracket cut")).toBeVisible();
    expect(screen.queryByText(/Nothing has been logged for this event yet/)).toBeNull();
    // The staff sessions list prints "For event: …" on each card.
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-sessions", 1] });
  });

  it("refreshes the job board and job lists for a job", async () => {
    api.fetchLink.mockResolvedValue(link());
    api.saveLink.mockResolvedValue(link({ event: faire }));
    api.fetchEventUse.mockResolvedValue(none);
    const { invalidate } = mount("request");
    fireEvent.change(await screen.findByLabelText("Logged for event"), { target: { value: "7" } });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-job-board", 1] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-service-requests", 1] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-service-job", 5] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-machine-use", 1] });
  });

  it("refreshes the bookings lists for a booking, and nothing when the save is refused", async () => {
    api.fetchLink.mockResolvedValue(link());
    api.saveLink.mockRejectedValueOnce(new Error("nope")).mockResolvedValue(link({ event: faire }));
    api.fetchEventUse.mockResolvedValue(none);
    const { invalidate } = mount("booking");
    fireEvent.change(await screen.findByLabelText("Logged for event"), { target: { value: "7" } });
    expect(await screen.findByText("Couldn't change the event. Try again.")).toBeVisible();
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ["booking-space"] });
    fireEvent.change(screen.getByLabelText("Logged for event"), { target: { value: "7" } });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-space"] }));
  });
});
