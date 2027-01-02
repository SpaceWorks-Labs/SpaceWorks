import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../test/announcer";
import { PHONE_RESEND_SECONDS } from "./phoneAuthApi";
import { PhoneSignInStep } from "./PhoneSignInStep";

const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), publicV1Request }));
afterEach(() => { vi.useRealTimers(); publicV1Request.mockReset(); });

const NOTICE = "If that number is registered, a code is on its way.";

// aud-a11y-r2 F11: "Send a new code" returns the same words; the notice is cleared first, so it is heard again.
it("announces the notice again when a new code is sent", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  publicV1Request.mockResolvedValue({ detail: NOTICE });
  render(<StrictMode><LiveAnnouncer><QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
    <PhoneSignInStep onSignedIn={vi.fn()} onMfaChallenge={vi.fn()} onBack={vi.fn()} />
  </QueryClientProvider></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  await waitFor(() => expect(log.said).toEqual([NOTICE]));
  // The cooldown sets its next one-second timer after each render, so run it one second at a time.
  for (let second = 0; second <= PHONE_RESEND_SECONDS; second += 1) await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  fireEvent.click(await screen.findByRole("button", { name: "Send a new code" }));
  await waitFor(() => expect(log.said).toEqual([NOTICE, NOTICE]));
});
