/**
 * line-operations-03-r2 R2-4 (decision 2160): the people-access writes (restrict, restore access) and the two
 * platform settings PATCHes (social sign-in, Stripe Connect) now answer 403 `recent_reauth_required` until the
 * caller has re-authenticated. These tests drive each screen through the real API client: the client asks the
 * step-up handler once and replays the same write, and when the step-up is declined the screen shows the refusal
 * instead of a success.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { API_V1_URL, clearAccessToken, setAccessToken } from "../../lib/api";
import { setReauthenticationHandler } from "../../lib/api/reauthentication";
import { setRouteSessionContext } from "../../lib/api/sessionContext";
import { AccountabilityPanel } from "./panels/AccountabilityPanel";
import type { Makerspace } from "./panels/shared";
import { AccountsSection } from "./platformParity/AccountsSection";
import { PlatformSocialAuthPanel } from "./PlatformSocialAuthPanel";
import { PlatformStripeConnectPanel } from "./PlatformStripeConnectPanel";

const { toast } = vi.hoisted(() => ({ toast: vi.fn() }));
vi.mock("../../components/ui/toastStore", async original => ({ ...(await original<object>()), toast }));
// jsdom has no IndexedDB, so the sign-in's removal of offline attendee names would add its own warning toast.
vi.mock("./offlineAttendeeCleanup", () => ({ clearOfflineAttendees: async () => undefined }));

const REFUSAL = "Confirm your identity to continue. Verification lasts ten minutes.";
const token = (surface: string) => `fake-header.${btoa(JSON.stringify({ user_id: 1, sid: "fake-session", surface }))}.fake-signature`;
const json = (body: unknown, status = 200) => Response.json(body, { status });

/** A server whose one protected write is refused until the step-up handler has said yes. */
function server(write: { method: string; path: string; reply: unknown }, reads: Record<string, unknown>) {
  let verified = false;
  const fetch = vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = url.slice(API_V1_URL.length);
    const method = init.method ?? "GET";
    if (method === write.method && path === write.path) {
      return verified ? json(write.reply) : json({ code: "recent_reauth_required", detail: REFUSAL }, 403);
    }
    if (method === "GET" && path.split("?")[0] in reads) return json(reads[path.split("?")[0]]);
    throw new Error(`Unexpected request: ${method} ${path}`);
  });
  vi.stubGlobal("fetch", fetch);
  const writes = () => fetch.mock.calls.filter(([url, init]) => url === API_V1_URL + write.path && init?.method === write.method);
  return { writes, verify: (answer: boolean) => vi.fn(async () => { verified = answer; return answer; }) };
}

function mount(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

let releaseHandler: (() => void) | undefined;
function stepUp(context: "person" | "platform", handler: () => Promise<boolean>) {
  setRouteSessionContext(context);
  setAccessToken(token(context), context);
  releaseHandler = setReauthenticationHandler(handler, context);
}

beforeEach(() => { toast.mockReset(); });
afterEach(() => {
  releaseHandler?.();
  clearAccessToken("person");
  clearAccessToken("platform");
  vi.unstubAllGlobals();
});

const member = { id: 7, username: "ada", account_kind: "member", is_active: true, mfa_enabled: false, staff_role_count: 0 };

async function findAccount() {
  fireEvent.change(screen.getByRole("textbox", { name: "User name" }), { target: { value: "ada" } });
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
}

describe("platform accounts: restrict and restore access", () => {
  it.each([[true], [false]])("restricts after one step-up and replays the write (verified: %s)", async (answer) => {
    const api = server({ method: "POST", path: "/admin/users/7/restrict", reply: {} },
      { "/admin/platform/accounts": [{ ...member, access_status: "active" }] });
    const handler = api.verify(answer);
    stepUp("platform", handler);
    mount(<AccountsSection />);
    await findAccount();
    fireEvent.click(await screen.findByRole("button", { name: "Restrict…" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Repeated damage" } });
    fireEvent.click(screen.getByRole("button", { name: "Restrict account" }));
    await waitFor(() => expect(handler).toHaveBeenCalledTimes(1));
    if (answer) {
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Account restricted."));
      expect(api.writes()).toHaveLength(2);
    } else {
      // The platform dialog maps the code through the shared auth error copy (`authErrorMessage`).
      expect(await screen.findByRole("alert")).toHaveTextContent("Confirm it's you, then try again.");
      expect(api.writes()).toHaveLength(1);
      expect(toast).not.toHaveBeenCalled();
    }
  });

  it("restores access after one step-up", async () => {
    const api = server({ method: "POST", path: "/admin/users/7/restore-access", reply: {} },
      { "/admin/platform/accounts": [{ ...member, access_status: "restricted" }] });
    const handler = api.verify(true);
    stepUp("platform", handler);
    mount(<AccountsSection />);
    await findAccount();
    fireEvent.click(await screen.findByRole("button", { name: "Restore access…" }));
    fireEvent.click(screen.getByRole("button", { name: "Restore access" }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Access restored."));
    expect(handler).toHaveBeenCalledTimes(1);
    expect(api.writes()).toHaveLength(2);
  });
});

describe("space accountability: restrict a requester", () => {
  const report = { overdue: [], problem_reports: [], restrictions: [],
    repeat_offenders: [{ requester_id: 5, username: "Ada", access_status: "active", damaged: 1, missing: 0,
      total_issues: 1, total_quantity: 1, restriction_reason: "" }],
    anonymous_accountability: { damaged: 0, missing: 0, total_issues: 0, total_quantity: 0 },
    truncated: { overdue: false, problem_reports: false, repeat_offenders: false } };

  it.each([[true], [false]])("closes the dialog only once the replayed write succeeds (verified: %s)", async (answer) => {
    const api = server({ method: "POST", path: "/admin/users/5/restrict", reply: {} }, { "/admin/makerspace/7/accountability": report });
    const handler = api.verify(answer);
    stepUp("person", handler);
    mount(<AccountabilityPanel makerspace={{ id: 7, slug: "forge" } as Makerspace} isSuperadmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Restrict…" }));
    const dialog = screen.getByRole("dialog", { name: "Restrict requester?" });
    fireEvent.change(within(dialog).getByLabelText("Reason for restriction"), { target: { value: "Repeated damage" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Restrict Ada" }));
    await waitFor(() => expect(handler).toHaveBeenCalledTimes(1));
    if (answer) {
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Restrict requester?" })).toBeNull());
      expect(api.writes()).toHaveLength(2);
    } else {
      expect(await within(dialog).findByText(REFUSAL)).toBeVisible();
      expect(api.writes()).toHaveLength(1);
    }
  });
});

describe("platform settings PATCHes", () => {
  const social = { google_enabled: false, apple_enabled: false, github_enabled: true, github_client_id: "old-id",
    github_client_secret_set: true, google_web_client_id: "", google_ios_client_id: "", google_android_client_id: "",
    apple_service_id: "", apple_native_app_ids: [], apple_team_id: "", apple_key_id: "", apple_private_key_set: false };

  it.each([[true], [false]])("saves social sign-in after one step-up (verified: %s)", async (answer) => {
    const api = server({ method: "PATCH", path: "/admin/platform/social-auth-settings", reply: social },
      { "/admin/platform/social-auth-settings": social });
    const handler = api.verify(answer);
    stepUp("platform", handler);
    mount(<PlatformSocialAuthPanel />);
    fireEvent.change(await screen.findByRole("textbox", { name: "GitHub client ID" }), { target: { value: "new-id" } });
    const save = screen.getByRole("button", { name: /save changes/i });
    expect(save).not.toHaveAttribute("aria-disabled");
    fireEvent.click(save);
    await waitFor(() => expect(handler).toHaveBeenCalledTimes(1));
    if (answer) {
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Social sign-in settings saved."));
      expect(api.writes()).toHaveLength(2);
    } else {
      expect(await screen.findByText(REFUSAL)).toBeVisible();
      expect(api.writes()).toHaveLength(1);
      expect(toast).not.toHaveBeenCalled();
    }
  });

  it.each([[true], [false]])("saves Stripe Connect after one step-up (verified: %s)", async (answer) => {
    const stripe = { id: 1, stripe_publishable_key_set: false, stripe_secret_key_set: false, stripe_webhook_secret_set: false,
      stripe_connect_client_id: "ca_old", application_fee_bps: 100, updated_at: "2026-12-01T00:00:00Z" };
    const api = server({ method: "PATCH", path: "/admin/platform/payment-settings", reply: stripe },
      { "/admin/platform/payment-settings": stripe });
    const handler = api.verify(answer);
    stepUp("platform", handler);
    mount(<PlatformStripeConnectPanel />);
    const input = (await screen.findAllByLabelText("Platform publishable key")).find(node => node.tagName === "INPUT")!;
    fireEvent.change(input, { target: { value: "pk_test_new" } });
    const save = screen.getByRole("button", { name: /save changes/i });
    expect(save).not.toHaveAttribute("aria-disabled");
    fireEvent.click(save);
    await waitFor(() => expect(handler).toHaveBeenCalledTimes(1));
    if (answer) {
      // The panel clears a key field only after the replayed write succeeded.
      await waitFor(() => expect(input).toHaveValue(""));
      expect(api.writes()).toHaveLength(2);
    } else {
      expect(await screen.findByText(REFUSAL)).toBeVisible();
      expect(input).toHaveValue("pk_test_new");
      expect(api.writes()).toHaveLength(1);
    }
  });
});
