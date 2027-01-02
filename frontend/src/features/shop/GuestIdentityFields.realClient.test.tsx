import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { cacheTenantPublishableKey } from "../../lib/api/client";
import { emptyGuest, GuestIdentityFields, guestReady } from "./GuestIdentityFields";

function Host() {
  const [guest, setGuest] = useState(emptyGuest);
  return <><GuestIdentityFields slug="lab" value={guest} onChange={setGuest} onSignIn={vi.fn()} />
    <button type="button" disabled={!guestReady(guest)}>Order</button></>;
}

beforeEach(() => { cacheTenantPublishableKey("lab", "pk-lab"); });
afterEach(() => { vi.unstubAllGlobals(); });

it("shows the code field after the server's empty 204, so a guest can order", async () => {
  // Only `fetch` is faked: the answer goes through the real request functions (user-journeys F1).
  const fetcher = vi.fn(async (_url: string, _init?: RequestInit) => new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={new QueryClient()}><Host /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Asha" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "asha@example.com" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  fireEvent.change(await screen.findByLabelText("Code from the email"), { target: { value: "123456" } });
  expect(screen.getByRole("button", { name: "Order" })).toBeEnabled();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(fetcher.mock.calls[0][0]).toContain("/public/m/lab/shop/email-code/");
});
