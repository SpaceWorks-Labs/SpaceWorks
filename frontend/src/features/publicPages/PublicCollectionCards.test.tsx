process.env.TZ = "Europe/Lisbon";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { PublicEventCards } from "./PublicCollectionCards";

// screens-01a-r6 sweep: the card printed the event's own hour without saying whose hour it is.
it("names the event's zone on a public event card when the reader is somewhere else", () => {
  const card = (title: string, timezone: string) => ({ title, starts_at: "2027-07-15T12:00:00Z", ends_at: "2027-07-15T14:00:00Z", event_url: null,
    kind: "event" as const, description: "", timezone, host: { name: "Forge", canonical_url: "/forge" } });
  const { host: _host, timezone, ...feed } = card("Feed", "Asia/Kolkata");
  render(<MemoryRouter><PublicEventCards rows={[card("Away", "Asia/Kolkata"), card("Here", "Europe/Lisbon"), { ...feed, timezone_name: timezone }] as never} /></MemoryRouter>);
  const [away, here, feedRow] = screen.getAllByRole("listitem");
  expect(away).toHaveTextContent(/Jul 15, 2027, 5:30\sPM GMT\+5:30 – Jul 15, 2027, 7:30\sPM GMT\+5:30/);
  expect(feedRow).toHaveTextContent(/5:30\sPM GMT\+5:30/); // the organization feed
  expect(here).toHaveTextContent(/Jul 15, 2027, 1:00\sPM – Jul 15, 2027, 3:00\sPM/);
});
