import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));

import { EventRoomBookingChoices } from "./EventRoomStepParts";

it("P6-F2: a booking that exactly covers the event window is offered, whatever the string form of its instants", async () => {
  mock.request.mockResolvedValue({ count: 1, next: null, previous: null, results: [
    { id: 5, space_id: 2, status: "confirmed", name: "Room hold", starts_at: "2026-12-18T10:00:00Z", ends_at: "2026-12-18T12:00:00Z", linked_event: null },
    { id: 6, space_id: 2, status: "confirmed", name: "Offset hold", starts_at: "2026-12-18T15:30:00+05:30", ends_at: "2026-12-18T17:30:00+05:30", linked_event: null },
  ] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <EventRoomBookingChoices spaceId={2} startsAt="2026-12-18T10:00:00.000Z" endsAt="2026-12-18T12:00:00.000Z" value={0} onChange={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByRole("option", { name: /#5/ })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: /#6/ })).toBeInTheDocument();
});
