import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { EventVenueReplacement } from "./EventVenueReplacement";

const room = (id: number, name: string) => ({ id, makerspace_id: 3, name, kind: "meeting", machine: null, is_active: true, staff_permissions: ["manage_reservations"] });

it("P6-F3: a replacement room past the first page of spaces can be chosen", async () => {
  const request = vi.fn(async (url: string) => url.endsWith("page=2")
    ? { results: [room(40, "Room forty")], next: null, previous: "p1" }
    : { results: [room(1, "Room one")], next: "p2", previous: null });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <EventVenueReplacement makerspaceId={3} eventId={4} expectedBookingId={7} currentWindow={null}
      request={request as never} queryKey={["venue", 3, 4]} onReplaced={vi.fn()} /></QueryClientProvider>);
  await screen.findByRole("option", { name: "Room one" });
  fireEvent.click(screen.getAllByRole("button", { name: /Next/ }).at(-1)!);
  expect(await screen.findByRole("option", { name: "Room forty" })).toBeInTheDocument();
});
