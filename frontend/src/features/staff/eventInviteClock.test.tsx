process.env.TZ = "Europe/Berlin";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { CollaborationInbox } from "./CollaborationInbox";
import { EventSeriesCollaborationInbox } from "./EventSeriesCollaborationInbox";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

const shared = { id: 7, host_name: "Host Lab", host_slug: "host", status: "invited", created_at: "", responded_at: null, timezone_name: "Asia/Kolkata" };
const show = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

// screens-01a-r4 F2: 21:30 in Berlin is 2:00 on the next day where the event is.
it("names the next date of an offered series on that date's own clock", async () => {
  staffRequest.mockResolvedValue([{ ...shared, series_id: 4, series_title: "Welding course", next_occurrence_at: "2027-01-15T20:30:00Z" }]);
  show(<EventSeriesCollaborationInbox makerspaceId={2} />);
  expect(await screen.findByText(/Next Jan 16, 2027.*2:00.*GMT\+5:30/)).toBeVisible();
});

it("names an offered event's start on the event's clock", async () => {
  staffRequest.mockResolvedValue([{ ...shared, event_id: 3, event_title: "Solder night", starts_at: "2027-01-15T20:30:00Z", ends_at: "2027-01-15T22:30:00Z" }]);
  show(<CollaborationInbox makerspaceId={2} />);
  expect(await screen.findByText(/Hosted by Host Lab · Jan 16, 2027.*2:00.*GMT\+5:30/)).toBeVisible();
});
