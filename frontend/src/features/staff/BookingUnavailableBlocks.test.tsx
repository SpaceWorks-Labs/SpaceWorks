import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const staffRequest = vi.fn();
vi.mock("../../lib/api", () => ({ staffRequest: (...args: unknown[]) => staffRequest(...args) }));

import { StructuredApiError } from "../../lib/api/errors";
import { BookingUnavailableBlocks, spaceWindow } from "./BookingUnavailableBlocks";

function renderBlocks() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><BookingUnavailableBlocks spaceId={7} /></QueryClientProvider>);
}

describe("BookingUnavailableBlocks", () => {
  it("shows outages and repairs with staff detail, never the nightly closures", async () => {
    staffRequest.mockResolvedValue({ timezone: "UTC", unavailable: [
      { starts_at: "2026-11-12T00:00:00Z", ends_at: "2026-11-12T09:00:00Z", kind: "closed", severity: "block", reason: "" },
      { starts_at: "2026-11-12T09:00:00Z", ends_at: "2026-11-13T09:00:00Z", kind: "room_outage", severity: "warn", reason: "Leaky roof" },
      { starts_at: "2026-11-14T09:00:00Z", ends_at: "2026-11-14T12:00:00Z", kind: "machine_repair", severity: "block", reason: "" },
    ] });
    renderBlocks();
    expect(await screen.findByText("Room out of service (bookings still allowed)")).toBeInTheDocument();
    expect(screen.getByText("Leaky roof")).toBeInTheDocument();
    expect(screen.getByText("Machine under repair")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(staffRequest.mock.calls[0][0]).toMatch(/^\/admin\/spaces\/7\/bookings\/availability\/\?starts_at=/);
  });

  it("renders nothing when the room is free or the read is refused for this access", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "403" }));
    const { container } = renderBlocks();
    await vi.waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("P5-F4: a failed read (not an access refusal) says so and offers Retry, so staff never read it as no outages", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(500, { detail: "boom" }));
    renderBlocks();
    expect(await screen.findByText("Unavailable times could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("P5-F4: the window starts at midnight in the space's zone, whatever the device zone", async () => {
    const now = new Date("2026-11-12T20:00:00Z"); // already 13 Nov in Kolkata
    expect(spaceWindow("Asia/Kolkata", now)).toEqual({ starts_at: "2026-11-12T18:30:00.000Z", ends_at: "2026-11-25T18:30:00.000Z" });
    staffRequest.mockResolvedValue({ timezone: "Asia/Kolkata", unavailable: [] });
    renderBlocks();
    await vi.waitFor(() => expect(staffRequest.mock.calls.some(([path]) =>
      new URLSearchParams(String(path).split("?")[1]).get("starts_at") === spaceWindow("Asia/Kolkata").starts_at)).toBe(true));
  });
});

it("names the space's zone when it is not the reader's (screens-01a-r4)", async () => {
  staffRequest.mockResolvedValue({ timezone: "Pacific/Kiritimati", unavailable: [
    { starts_at: "2026-11-12T11:00:00Z", ends_at: "2026-11-12T13:00:00Z", kind: "room_outage", severity: "warn", reason: "" }] });
  renderBlocks();
  expect(await screen.findByText(/Nov 13, 2026.*1:00.*GMT\+14 – .*3:00.*GMT\+14/)).toBeInTheDocument();
});
