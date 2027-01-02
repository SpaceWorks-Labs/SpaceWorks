import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { EventSeriesCollaborationInbox } from "./EventSeriesCollaborationInbox";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

const row = (status: string) => ({ id: 11, series_id: 4, series_title: "Welding course", host_name: "Host Lab",
  host_slug: "host", status, next_occurrence_at: null, created_at: "", responded_at: null });
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>
    <EventSeriesCollaborationInbox makerspaceId={2} />
  </MemoryRouter></QueryClientProvider>);
}

beforeEach(() => staffRequest.mockReset());

// persona-fx-events-r2 F7: an accepted series partner can leave, after confirming, through the answer route.
it("offers Stop collaborating on an accepted series and sends a decline after confirmation", async () => {
  staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
    Promise.resolve(init?.method === "POST" ? row("declined") : [row("accepted")]));
  mount();
  const leave = await screen.findByRole("button", { name: "Stop collaborating" });
  expect(leave).not.toHaveAttribute("aria-disabled");
  fireEvent.click(leave);
  const dialog = await screen.findByRole("dialog", { name: "Stop co-hosting Welding course?" });
  expect(within(dialog).getByText(/Host Lab is told/)).toBeVisible();
  expect(writes()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "Stop collaborating" }));
  await waitFor(() => expect(writes()).toHaveLength(1));
  expect(writes()[0][0]).toBe("/admin/event-series-collaborations/11/respond/");
  expect(JSON.parse(writes()[0][1].body as string)).toEqual({ accept: false });
});

it("keeps Accept and Decline for an open series invitation and offers no leave once declined", async () => {
  staffRequest.mockResolvedValue([row("invited"), { ...row("declined"), id: 12, series_title: "Laser course" }]);
  mount();
  expect(await screen.findByRole("button", { name: "Accept Welding course" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Decline Welding course" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop collaborating" })).toBeNull();
});

it("r2 F7: with two series invitations, each Accept and Decline names its series", async () => {
  staffRequest.mockResolvedValue([row("invited"), { ...row("invited"), id: 12, series_title: "Laser course" }]);
  mount();
  expect(await screen.findByRole("button", { name: "Accept Welding course" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Accept Laser course" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Decline Laser course" })).toBeInTheDocument();
});
