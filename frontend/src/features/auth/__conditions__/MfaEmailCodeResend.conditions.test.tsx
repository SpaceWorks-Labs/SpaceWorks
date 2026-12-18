import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { API_V1_URL } from "../../../lib/api";
import { MfaEmailCodeResend } from "../MfaEmailCodeResend";

vi.mock("../../../lib/api/authFreeze", () => ({ freezeBeforeAuthMutation: vi.fn() }));
const challenge = "fake-mfa-challenge";
const request = () => [`${API_V1_URL}/auth/login-code/resend`, {
  method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ challenge }),
}];
function mount(fetcher: ReturnType<typeof vi.fn>, initialResends = 2) {
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={new QueryClient()}><MfaEmailCodeResend challenge={challenge} initialResends={initialResends} /></QueryClientProvider>);
}
afterEach(() => vi.unstubAllGlobals());

it("sends one resend while pending and locks the control when the budget is exhausted", async () => {
  let complete!: (value: Response) => void;
  const fetcher = vi.fn(() => new Promise<Response>(resolve => { complete = resolve; }));
  mount(fetcher);
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  await waitFor(() => expect(fetcher.mock.calls).toEqual([request()]));
  const pending = screen.getByRole("button", { name: "Sending…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(fetcher).toHaveBeenCalledOnce();
  complete(Response.json({ resends_left: 0 }));
  expect(await screen.findByText("We sent a new code. That was the last resend.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Send a new code" })).toBeDisabled();
  expect(screen.getByText("No resends left. Restart sign-in to get a new code.")).toBeVisible();
});

it("shows the server wait on a 429 network block", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "ip_blocked", detail: "Blocked." }, {
    status: 429, headers: { "Retry-After": "120" },
  }));
  mount(fetcher);
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Too many failed sign-ins from your network. Try again in about 2 minutes.");
  expect(fetcher.mock.calls).toEqual([request()]);
});

it("explains a refused resend without a Retry button", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({ code: "login_code_invalid", detail: "This code can no longer be sent. Start signing in again." }, { status: 400 }));
  mount(fetcher);
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  expect((await screen.findByRole("alert")).textContent).toBe("This code can no longer be sent. Start signing in again.");
  expect(screen.getByRole("button", { name: "Send a new code" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(fetcher.mock.calls).toEqual([request()]);
});

it("keeps resend available after a temporary delivery failure", async () => {
  const detail = "Email is temporarily unavailable.";
  const fetcher = vi.fn().mockResolvedValueOnce(Response.json({ detail }, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ resends_left: 1 }));
  mount(fetcher);
  fireEvent.click(screen.getByRole("button", { name: "Send a new code" }));
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  const retry = screen.getByRole("button", { name: "Send a new code" });
  expect(retry).toBeEnabled();
  fireEvent.click(retry);
  expect(await screen.findByText("We sent a new code. 1 resend left.")).toBeVisible();
  expect(fetcher.mock.calls).toEqual([request(), request()]);
});
