/** line-web-02-r3 F4: event times show in the event's zone with that zone named; a calendar day never shifts. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { publicV1Request } from "../../lib/api";
import { EventDiscoverPage } from "./EventDiscoverPage";
import type { MyPrize } from "./prizes/api";
import { PrizeCard } from "./prizes/PrizeCard";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));

const IST = /GMT\+5:30|IST/;

it("shows a discovery card in the event's zone when the server sends it", async () => {
  vi.mocked(publicV1Request).mockImplementation(async path => path.includes("/organizers/") ? { next: null, results: [] } : {
    count: 1, next: null, previous: null, results: [{ title: "Laser intro", description: "", url: "/one", image_url: null, image_alt: "",
      date: "2026-11-01T10:00:00Z", starts_at: "2026-11-01T10:00:00Z", timezone_name: "Asia/Kolkata", location: "Lab",
      availability: "Available", audience_label: "", revision: "1", registration_count: null, makerspace_name: "Forge" }] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><EventDiscoverPage /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/Forge · Nov 1, 2026, 3:30\sPM/)).toHaveTextContent(IST);
});

it("shows a prize deadline in the event's zone and paid_on as the same calendar day", () => {
  const prize = { award_id: 5, event_id: 42, event_title: "Build Weekend", prize_name: "Best build", rank: 1, kind: "cash", value_text: "",
    currency: "INR", status: "paid", my_share: null, claim: null, claim_deadline: "2026-12-10T12:00:00Z", timezone_name: "Asia/Kolkata",
    is_leader: true, allowed_actions: [], tax_id_requested: false, payee_templates: [],
    my_payout: { gross: "100", tds: "0", net: "100", currency: "INR", paid_on: "2026-12-01" } } as unknown as MyPrize;
  const first = render(<PrizeCard prize={prize} makerspaceId={9} actorId={17} pending={false} send={() => {}} />);
  expect(screen.getByText("Dec 1, 2026")).toBeVisible();
  first.unmount();
  render(<PrizeCard prize={{ ...prize, my_payout: null }} makerspaceId={9} actorId={17} pending={false} send={() => {}} />);
  expect(screen.getByText(/5:30\sPM/)).toHaveTextContent(IST);
});
