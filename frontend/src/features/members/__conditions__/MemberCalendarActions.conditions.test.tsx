import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest, memberRequestBlob } from "../../../lib/api";
import { notifySessionCleared } from "../../../lib/api/sessionContext";
import { MemberCalendarActions } from "../MemberCalendarActions";

const session = vi.hoisted(() => ({ owner: "one" }));
vi.mock("../../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: session.owner }) }));
vi.mock("../../../lib/api/sessionTokens", async (original) => ({
  ...await original<typeof import("../../../lib/api/sessionTokens")>(), getSessionOwner: () => session.owner,
}));
vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), memberRequestBlob: vi.fn(),
}));

const request = vi.mocked(memberRequest);
const requestBlob = vi.mocked(memberRequestBlob);
const feed = "/member/makerspaces/7/event-calendar-feed/";
const calendar = "/member/makerspaces/7/event-registrations/calendar.ics";
const key = ["member", "forge", "event-calendar-feed", "person", "one"];
const post = { method: "POST", body: JSON.stringify({ confirm_bearer_risk: true }) };
const revoke = { method: "DELETE" };
const secret = "https://example.test/calendar/private.ics";
const canonical = "This item doesn't exist or you can't access it.";

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemberCalendarActions makerspaceId={7} makerspaceSlug="forge" /></QueryClientProvider>);
  return client;
}

beforeEach(() => { session.owner = "one"; request.mockReset(); requestBlob.mockReset(); });

it("P4-19 shows clipboard failure and keeps the private link available", async () => {
  const original = Object.getOwnPropertyDescriptor(navigator, "clipboard");
  Object.defineProperty(navigator, "clipboard", {
    configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("Clipboard denied")) },
  });
  request.mockImplementation(async (_path, init) => init?.method === "POST"
    ? { feed_url: secret, token_hint: "private.ics" } : { enabled: false, token_hint: null });
  try {
    show();
    const create = await screen.findByRole("button", { name: "Create subscription link" });
    await waitFor(() => expect(create).toBeEnabled());
    fireEvent.click(create);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, create link" }));
    fireEvent.click(await screen.findByRole("button", { name: "Copy link" }));

    expect(await screen.findByText(/Couldn't copy the link/)).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Private calendar subscription link" })).toHaveValue(secret);
    expect(screen.queryByText("Link copied")).not.toBeInTheDocument();
  } finally {
    if (original) Object.defineProperty(navigator, "clipboard", original);
    else Reflect.deleteProperty(navigator, "clipboard");
  }
});

it("downloads the account calendar without changing its subscription", async () => {
  request.mockResolvedValue({ enabled: false, token_hint: null });
  const blob = new Blob(["BEGIN:VCALENDAR"], { type: "text/calendar" });
  requestBlob.mockResolvedValue(blob);
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  const create = vi.fn().mockReturnValue("blob:calendar");
  const release = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = create;
    static revokeObjectURL = release;
  });
  try {
    const client = show();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(screen.getByRole("button", { name: "Download calendar" }));
    await waitFor(() => expect(download).toHaveBeenCalledTimes(1));
    expect(requestBlob).toHaveBeenCalledExactlyOnceWith(calendar);
    expect(create).toHaveBeenCalledExactlyOnceWith(blob);
    expect(release).toHaveBeenCalledExactlyOnceWith("blob:calendar");
    expect(invalidate).not.toHaveBeenCalled();
  } finally {
    download.mockRestore();
    vi.unstubAllGlobals();
  }
});

it.each([false, true])("creates or replaces a private calendar link with bearer confirmation (existing=%s)", async replacing => {
  let enabled = replacing;
  let finish: () => void = () => undefined;
  request.mockImplementation((_path, init) => init?.method === "POST"
    ? new Promise(resolve => { finish = () => { enabled = true; resolve({ feed_url: secret, token_hint: "private.ics" }); }; })
    : Promise.resolve({ enabled, token_hint: enabled ? "private.ics" : null }) as never);
  const client = show();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const label = replacing ? "Rotate subscription link" : "Create subscription link";
  const launcher = await screen.findByRole("button", { name: label });
  await waitFor(() => expect(launcher).toBeEnabled());
  fireEvent.click(launcher);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(replacing
    ? "This will replace your private calendar link. Anyone with the link can see your event schedule. Continue?"
    : "This will create a private calendar link. Anyone with the link can see your event schedule. Continue?")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request.mock.calls).toEqual([[feed]]);
  fireEvent.click(launcher);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: replacing ? "Yes, replace link" : "Yes, create link" }));
  await waitFor(() => expect(launcher).toBeDisabled());
  fireEvent.click(launcher);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[feed, post]]);
  finish();
  expect(await screen.findByRole("textbox", { name: "Private calendar subscription link" })).toHaveValue(secret);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(client.getMutationCache().getAll()[0]?.state.data).toBeUndefined();
});

it("revokes the confirmed link, refreshes its status and hides the old share controls", async () => {
  let enabled = true;
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "DELETE") { enabled = false; return undefined as never; }
    return { enabled, token_hint: enabled ? "private.ics" : null } as never;
  });
  const client = show();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  fireEvent.click(await screen.findByRole("button", { name: "Revoke link" }));
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The current link will stop working for everyone who has it. You can create a new link later.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request.mock.calls).toEqual([[feed]]);
  fireEvent.click(screen.getByRole("button", { name: "Revoke link" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, revoke link" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Create subscription link" })).toBeEnabled());
  expect(request.mock.calls).toEqual([[feed], [feed, revoke], [feed]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: key });
  expect(screen.queryByRole("button", { name: "Revoke link" })).toBeNull();
});

it.each([
  [403, "permission_denied", "Active membership is required.", "Active membership is required."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", "events is turned off for this makerspace.", "events is turned off for this makerspace."],
  [404, "feature_disabled", "The event calendar feed is turned off here.", "The event calendar feed is turned off here."],
] as const)("disables creating a link for calendar read refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show();
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getQueryState(key)?.error).toMatchObject({ status, code });
  expect(screen.getByRole("button", { name: "Create subscription link" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenCalledExactlyOnceWith(feed);
});

it("offers Retry after a calendar read outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ enabled: false, token_hint: null });
  const client = show();
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(screen.getByRole("button", { name: "Create subscription link" })).toBeEnabled());
  expect(request.mock.calls).toEqual([[feed], [feed]]);
});

it("drops a calendar bearer link returned after the session owner changes", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation((_path, init) => init?.method === "POST"
    ? new Promise(resolve => { finish = resolve; }) : Promise.resolve({ enabled: false, token_hint: null }) as never);
  show();
  await waitFor(() => expect(screen.getByRole("button", { name: "Create subscription link" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Create subscription link" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, create link" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith(feed, post));
  await act(async () => {
    session.owner = "";
    notifySessionCleared("person");
    finish({ feed_url: secret, token_hint: "private.ics" });
  });
  expect(screen.queryByRole("textbox", { name: "Private calendar subscription link" })).toBeNull();
  expect(screen.queryByDisplayValue(secret)).toBeNull();
});

it("hides private calendar controls without an account owner", () => {
  session.owner = "";
  show();
  expect(screen.queryByText("My event calendar")).toBeNull();
  expect(request).not.toHaveBeenCalled();
  expect(requestBlob).not.toHaveBeenCalled();
});

it.each([
  ["POST", 404, "feature_disabled", "The event calendar feed is turned off here.", "The event calendar feed is turned off here."],
  ["POST", 403, "permission_denied", "Active membership is required.", "Active membership is required."],
  ["DELETE", 404, "not_found", "Not found.", canonical],
  ["DELETE", 404, "module_disabled", "events is turned off for this makerspace.", "events is turned off for this makerspace."],
] as const)("explains calendar %s refusal %s %s without Retry", async (method, status, code, detail, copy) => {
  const enabled = method === "DELETE";
  request.mockImplementation(async (_path, init) => {
    if (init?.method === method) throw new StructuredApiError(status, { code, detail });
    return { enabled, token_hint: enabled ? "last" : null } as never;
  });
  const client = show();
  const launcher = await screen.findByRole("button", { name: enabled ? "Revoke link" : "Create subscription link" });
  await waitFor(() => expect(launcher).toBeEnabled());
  fireEvent.click(launcher);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: enabled ? "Yes, revoke link" : "Yes, create link" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[feed, enabled ? revoke : post]]);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("textbox", { name: "Private calendar subscription link" })).toBeNull();
});

it("offers Retry for a calendar download outage without requesting two downloads while pending", async () => {
  let fail: (error: Error) => void = () => undefined;
  request.mockResolvedValue({ enabled: false });
  requestBlob.mockImplementation(() => new Promise((_resolve, reject) => { fail = reject; }));
  const client = show();
  fireEvent.click(screen.getByRole("button", { name: "Download calendar" }));
  const busy = await screen.findByRole("button", { name: "Preparing…" });
  expect(busy).toBeDisabled();
  fireEvent.click(busy);
  expect(requestBlob).toHaveBeenCalledExactlyOnceWith(calendar);
  fail(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(requestBlob.mock.calls).toEqual([[calendar], [calendar]]));
});
