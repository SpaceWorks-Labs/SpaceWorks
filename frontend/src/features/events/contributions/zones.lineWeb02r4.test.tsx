/** Line-web-02-r4 F2: the website programme and volunteer shifts show the event's zone, not the viewer's. */
process.env.TZ = "UTC";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { WebsiteProgramme } from "../PublicEventWebsite";
import type { PublicEventWebsiteData, WebsiteSession } from "../websiteTypes";
import { ShiftBrowser } from "./ShiftBrowser";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: request }));

// 04:30Z is 10:00 in India; 05:30Z is 11:00. The viewer is in UTC, where the same instants read 4:30 and 5:30.
const starts = "2026-12-01T04:30:00Z", ends = "2026-12-01T05:30:00Z";

it("shows website programme times in the programme's zone", () => {
  const session = { slug: "talk", title: "Opening talk", body: "", visibility: "published", starts_at: starts, ends_at: ends,
    track: null, room: null, speakers: [] } as unknown as WebsiteSession;
  const website = { revision: 1, released: true, sections: [], sessions: [session], assets: [], timezone_name: "Asia/Kolkata" } as unknown as PublicEventWebsiteData;
  render(<WebsiteProgramme website={website} />);
  const line = screen.getByText(/Dec 1, 2026/).closest("p")!;
  expect(line).toHaveTextContent(/10:00\s?AM GMT\+5:30/);
  expect(line).toHaveTextContent(/11:00\s?AM/);
});

it("shows volunteer shift times in the event's zone", async () => {
  request.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 7, posting_id: 4, task: "Welcome guests",
    available: 1, starts_at: starts, ends_at: ends, signup: null, timezone_name: "Asia/Kolkata" }] });
  render(<QueryClientProvider client={new QueryClient()}>
    <ShiftBrowser scope={{ accountId: 17, makerspaceId: 9, eventId: 42 }} assignments={[]} />
  </QueryClientProvider>);
  const line = (await screen.findByText(/Dec 1, 2026/)).closest("p")!;
  expect(line).toHaveTextContent(/10:00\s?AM GMT\+5:30/);
  expect(line).toHaveTextContent(/11:00\s?AM/);
});
