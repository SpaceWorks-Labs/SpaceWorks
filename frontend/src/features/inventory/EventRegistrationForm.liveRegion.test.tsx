import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { cacheTenantPublishableKey, clearAccessToken, setAccessToken } from "../../lib/api/client";
import { setRouteSessionContext } from "../../lib/api/sessionContext";
import { listenToAnnouncer } from "../../test/announcer";
import { EventRegistrationForm } from "./EventRegistrationForm";

vi.mock("../../features/staff/eventCheckInOfflineStore", () => ({ wipeOfflineScopes: vi.fn(async () => undefined) }));
vi.mock("../../lib/charges", () => ({ useChargesOn: () => false }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
const person = `e30.${btoa(JSON.stringify({ user_id: 7 }))}.signature`;

afterEach(() => { clearAccessToken("person"); vi.unstubAllGlobals(); });

// Decision 2178 and aud-a11y-r2 F5: focus moves to the result, which reads it; the announcer must not read it again.
it("reads the registration result once, by moving focus to the named card", async () => {
  setRouteSessionContext("person"); setAccessToken(person, "person");
  cacheTenantPublishableKey("lab", "lab-key");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ status: "registered" }), { status: 201 })));
  render(<QueryClientProvider client={new QueryClient()}><LiveAnnouncer>
    <EventRegistrationForm makerspaceSlug="lab" publicToken="event" waitlist={false} approvalRequired={false} customForm={[]} />
  </LiveAnnouncer></QueryClientProvider>);
  const log = listenToAnnouncer();
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("group", { name: "Registration received" })));
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(log.said).toEqual([]);
});
