import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { toastStore } from "../../../components/ui/toastStore";
import { HostingRequestDrawer } from "./HostingRequestDrawer";
import type { HostingRequestDetail, HostingRequestState } from "./onboardingApi";

const detail = (status: HostingRequestState): HostingRequestDetail => ({
  id: 4, status, source: "public", space_name: "Harbour Works", proposed_slug: "harbour", location: "Kochi",
  expected_members: 120, applicant_name: "Mira", applicant_email: "mira@example.com", applicant_phone: "", space_website_url: "",
  description: "A waterfront workshop.", organization_choice: "own", new_organization_name: "", inviter_summary: "",
  created_at: "2026-11-01T00:00:00Z", verified_at: null, decided_at: null, changes_note: "", created_makerspace: null, revisions: [],
});
function show(status: HostingRequestState) {
  // Only `fetch` is faked: the resend answers an empty 204, which must read as done.
  const fetcher = vi.fn(async (_url: string, init?: RequestInit) => init?.method === "POST"
    ? new Response(null, { status: 204 }) : new Response(JSON.stringify(detail(status)), { status: 200 }));
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HostingRequestDrawer id={4} onClose={vi.fn()} /></QueryClientProvider>);
  return fetcher;
}
afterEach(() => { vi.unstubAllGlobals(); });

it.each(["pending_verification", "changes_requested"] as const)("sends a new applicant link while the request is %s", async status => {
  const fetcher = show(status);
  fireEvent.click(await screen.findByRole("button", { name: "Resend link…" }));
  const dialog = await screen.findByRole("dialog", { name: "Send the applicant a new link?" });
  expect(within(dialog).getByText(/mira@example\.com gets an email/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Send the applicant a new link?" })).toBeNull());
  expect(toastStore.snapshot().map(row => row.message)).toContain("New link is on its way.");
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST").map(([url]) => url))
    .toEqual([expect.stringContaining("/admin/platform/hosting-requests/4/resend-link")]);
});

it("offers no new link once the applicant has none", async () => {
  show("submitted");
  await screen.findByText("Mira · mira@example.com");
  expect(screen.queryByRole("button", { name: "Resend link…" })).toBeNull();
});

it("reads the request again when the server refuses, because the applicant acted meanwhile", async () => {
  let status: HostingRequestState = "pending_verification";
  const fetcher = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method !== "POST") return new Response(JSON.stringify(detail(status)), { status: 200 });
    status = "submitted";
    return new Response(JSON.stringify({ detail: "This request has no applicant link to resend.", code: "invalid_transition" }), { status: 409 });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HostingRequestDrawer id={4} onClose={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Resend link…" }));
  const dialog = await screen.findByRole("dialog", { name: "Send the applicant a new link?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Send link" }));
  expect(await within(dialog).findByText(/no applicant link to resend/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Resend link…" })).toBeNull());
});

it("says when the link could not be delivered", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ ...detail("pending_verification"), latest_link_delivery: "failed" }), { status: 200 })));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><HostingRequestDrawer id={4} onClose={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByText("Could not be sent")).toBeVisible();
});
