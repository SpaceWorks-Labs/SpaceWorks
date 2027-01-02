import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { RequoteRegistration } from "./RequoteRegistration";

// Only `fetch` is fake: with `staffRequest` mocked, an address holding `/api/v1` twice looked right (journeys-fix-r2 F1).
afterEach(() => vi.unstubAllGlobals());

it("sends the new price to the one real address", async () => {
  const fetcher = vi.fn(async (_url: string, _init?: RequestInit) => new Response("{}", { status: 200 }));
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={new QueryClient()}>
    <RequoteRegistration makerspaceId={1} eventId={3} row={{ id: 7, event_id: 3, name: "Asha", email: "a@example.test", phone: "",
      status: "waitlisted", payment: null, created_at: "2026-01-01T00:00:00Z", quoted_currency: "inr", quote_outdated: true }} />
  </QueryClientProvider>);
  fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "6" } });
  fireEvent.click(screen.getByRole("button", { name: "Quote again" }));
  await waitFor(() => expect(fetcher.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
  const [url] = fetcher.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(new URL(url, "http://localhost").pathname).toBe("/api/v1/admin/event-registrations/7/requote/");
});
