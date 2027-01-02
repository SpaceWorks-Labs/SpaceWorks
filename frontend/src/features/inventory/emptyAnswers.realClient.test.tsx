import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { cacheTenantPublishableKey, clearAccessToken, setAccessToken } from "../../lib/api/client";
import { ContactFields } from "./ContactFields";
import { NotifyWhenBack } from "./NotifyWhenBack";
import { useContactRequest } from "./useContactRequest";
import { useRequestDraft } from "./useRequestDraft";

// Only `fetch` is faked, so each empty answer goes through the real request functions (user-journeys F2, F3).
const show = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

beforeEach(() => { cacheTenantPublishableKey("lab", "pk-lab"); clearAccessToken(); });
afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); });

function Borrow() {
  const contact = useContactRequest("lab", useRequestDraft(), true);
  return <ContactFields contact={contact.details!} />;
}

it("borrowing without an account says the code was sent after an empty 202", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 202, headers: { "X-Request-ID": "ref-1234" } })));
  show(<Borrow />);
  fireEvent.change(screen.getByLabelText("Email (staff only)"), { target: { value: "asha@example.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  expect(await screen.findByText(/We sent a 6-digit code/)).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("cancelling a notification flips the button after an empty 204", async () => {
  setAccessToken("access");
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => init?.method === "DELETE"
    ? new Response(null, { status: 204 }) : new Response('{"subscribed":true}', { status: 200 })));
  show(<NotifyWhenBack slug="lab" productId={7} availability={{ mode: "status_only", label: "Unavailable" }} />);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel notification" }));
  expect(await screen.findByRole("button", { name: "Notify me when back" })).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});
