import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { CrewPanel, crewLinkReach } from "./CrewPanel";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string) => path.includes("participation-settings")
    ? { crew_signup_open: true, crew_approval_required: false, crew_public_section: false }
    : path.includes("catering") ? { approved: 0, with_needs: 0, needs: [] } : []);
});

it.each([
  ["an unlisted event", { is_public: true, listing: "unlisted" }, /people registered for this event can use this link\. Use Add to crew/],
  ["an event that is not public", { is_public: false, listing: "listed", registration_audience: "invite" }, /Use Add to crew/],
  ["an invite-only event", { is_public: true, listing: "listed", registration_audience: "invite" }, /people you invited by e-mail can use this link/],
  ["a listed public event", { is_public: true, listing: "listed" }, null],
] as const)("tells the organiser who can use the crew link of %s", async (_name, event, sentence) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <CrewPanel eventId={9} signupUrl="https://space.example/crew" reach={crewLinkReach(event)} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("https://space.example/crew")).toBeVisible();
  if (sentence) expect(screen.getByText(sentence)).toBeVisible();
  else expect(screen.queryByText(/can use this link/)).toBeNull();
});

it("says that the sign-up settings and the catering numbers could not be loaded", async () => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (path.includes("participation-settings") || path.includes("catering")) throw new StructuredApiError(503, { detail: "Service unavailable" });
    return [];
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <CrewPanel eventId={9} signupUrl="https://space.example/crew" /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText(/Couldn't load the crew sign-up settings/)).toBeVisible();
  expect(await screen.findByText(/Couldn't load the catering numbers/)).toBeVisible();
});
