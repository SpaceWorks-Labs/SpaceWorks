import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { EventsPanel } from "./EventsPanel";

vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()),
  staffRequest: vi.fn(async (path: string) => path.endsWith("/currency") ? { default_currency: "eur" } : { count: 0, results: [], next: null, previous: null }) }));
vi.mock("./eventsApi", () => ({
  useEvents: () => ({ data: { count: 0, previous: null, next: null, results: [] }, isLoading: false, error: null, refetch: vi.fn() }),
  useCreateEvent: () => ({ mutate: vi.fn(), reset: vi.fn(), isPending: false }),
}));
vi.mock("./eventSeriesApi", () => ({
  useEventSeriesList: () => ({ data: { count: 0, results: [] }, isLoading: false, error: null, refetch: vi.fn() }),
  useCreateEventSeries: () => ({ mutate: vi.fn(), reset: vi.fn(), isPending: false }), EVENT_SERIES_PAGE_SIZE: 24,
}));
vi.mock("./EventCreatePreview", () => ({ EventCreatePreview: ({ currency }: { currency?: string }) => <p>Preview currency: {currency ?? "none"}</p> }));
vi.mock("./EventPartnersSection", async (original) => ({ ...(await original<typeof import("./EventPartnersSection")>()), EventPartnersSection: () => null }));
vi.mock("./EventCollaborationReview", () => ({ useEventCollaborationReview: () => ({}) }));
vi.mock("./ListViewControls", () => ({ ListViewControls: () => null }));

it("P6-F11: a space with no events yet still previews the new event's price in the space currency", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/admin/events"]}><EventsPanel makerspaceId={3} /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getAllByRole("button", { name: "New event" })[0]);
  // Below the tablet width the preview sits in a collapsed section; open it.
  const toggle = screen.queryByRole("button", { name: /Event preview/ });
  if (toggle) fireEvent.click(toggle);
  expect(await screen.findByText("Preview currency: eur")).toBeInTheDocument();
});
