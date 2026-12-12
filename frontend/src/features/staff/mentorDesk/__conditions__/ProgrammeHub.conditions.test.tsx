import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formatDateTime } from "../../../../lib/format";
import { StructuredApiError } from "../../../../lib/api/errors";
import { NextUpEvents } from "../../eventProgramme/NextUpEvents";
import { MentorAnalytics } from "../MentorAnalytics";

// Lane UX-C (decisions 1089/1090), journey J7 "programme hub and mentor desk": mentor analytics under the
// server-answer states (with the stale-session copy), translated minutes, scope wording, and the next-up list's
// shared date format and empty line.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 };
const dist = (seconds: number | null) => ({ n: seconds === null ? 0 : 3, average_seconds: seconds, median_seconds: seconds, p90_seconds: seconds });
const analytics = (over: object = {}) => ({ completed_checkins: 4, open_help: 1, first_response: dist(150), help_duration: dist(null),
  visit_duration: dist(600), expired_leases: 0, scope: "event", ...over });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><MentorAnalytics scope={scope} /></MemoryRouter></QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });

describe("mentor analytics", () => {
  it("shows minutes as translated words and No data yet for an empty series", async () => {
    api.staffRequest.mockResolvedValue(analytics());
    show();
    expect(await screen.findByText("Mentoring overview")).toBeInTheDocument();
    expect(await screen.findAllByText("2.5 min")).toHaveLength(3);
    expect(screen.getAllByText("No data yet").length).toBe(3);
    expect(screen.getAllByText("10.0 min").length).toBe(3);
  });

  it("names a mentor's own view", async () => {
    api.staffRequest.mockResolvedValue(analytics({ scope: "own" }));
    show();
    expect(await screen.findByText("Your mentoring")).toBeInTheDocument();
  });

  it("uses the changed-elsewhere copy for a stale answer, without Retry", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "Stale.", code: "stale_version" }));
    show();
    expect(await screen.findByText(/changed in another session/)).toBeInTheDocument();
    expect(screen.queryByText("Stale.")).toBeNull();
    expect(screen.queryByRole("button", { name: /retry|try again/i })).toBeNull();
  });

  it("offers Retry on an outage and recovers", async () => {
    api.staffRequest.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Down." })).mockResolvedValue(analytics());
    show();
    fireEvent.click(await screen.findByRole("button", { name: /retry|try again/i }));
    expect(await screen.findByText("Mentoring overview")).toBeInTheDocument();
  });
});

describe("next up events", () => {
  const event = { id: 1, title: "Build night", starts_at: "2026-12-01T18:00:00Z", ends_at: "2026-12-01T21:00:00Z", href: "/admin/events?event=1" };

  it("dates an upcoming event in the shared format and links to it", () => {
    render(<MemoryRouter><NextUpEvents events={[event]} now={new Date("2026-11-26T10:00:00Z")} /></MemoryRouter>);
    expect(screen.getByText(formatDateTime(event.starts_at))).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open event" })).toBeInTheDocument();
  });

  it("says Happening now once it has started, and gives an empty line with no events", () => {
    const view = render(<MemoryRouter><NextUpEvents events={[event]} now={new Date("2026-12-01T19:00:00Z")} /></MemoryRouter>);
    expect(screen.getByText("Happening now")).toBeInTheDocument();
    view.unmount();
    render(<MemoryRouter><NextUpEvents events={[]} /></MemoryRouter>);
    expect(screen.getByText("No upcoming events for your access.")).toBeInTheDocument();
  });
});
