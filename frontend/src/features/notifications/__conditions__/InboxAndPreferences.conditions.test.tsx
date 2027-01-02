import { MemoryRouter, Route, Routes } from "react-router-dom";
import { InboxRowActions } from "../InboxRowActions";
import { PersonalInbox } from "../PersonalInbox";
import { PreferenceCentre } from "../PreferenceCentre";
import { UnsubscribePage } from "../UnsubscribePage";
import { inboxUnreadKey, personalRecipientKey } from "../personalQueryKeys";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const path = "/notifications/inbox/7";
const posted = (request: typeof memberRequest) => request.mock.calls.filter(([, init]) => init?.method === "POST");
const when = "2026-10-11T00:00:00Z";

it("snoozes for a day, archives, and restores using only the row action and refresh callback", async () => {
  memberRequest.mockResolvedValue({});
  const changed = vi.fn();
  const view = mount(<InboxRowActions path={path} id={2} member archived={false} onChanged={changed} />);
  const before = Date.now();
  fireEvent.click(screen.getByRole("button", { name: "Snooze a day" }));
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  const timestamp = JSON.parse(memberRequest.mock.calls[0][1].body).until;
  expect(Date.parse(timestamp)).toBeGreaterThanOrEqual(before + 86_400_000);
  expect(Date.parse(timestamp)).toBeLessThanOrEqual(Date.now() + 86_400_000);
  const archive = screen.getByRole("button", { name: "Archive" });
  await waitFor(() => { expect(archive).toBeEnabled(); expect(archive).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(archive);
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(2));
  view.rerender(<QueryClientProvider client={view.client}><InboxRowActions path={path} id={2} member archived onChanged={changed} /></QueryClientProvider>);
  expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
  const restore = screen.getByRole("button", { name: "Restore" });
  await waitFor(() => { expect(restore).toBeEnabled(); expect(restore).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(restore);
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(3));
  expect(posted(memberRequest)).toEqual([
    [path + "/2/snooze", { method: "POST", body: JSON.stringify({ until: timestamp }) }],
    [path + "/2/archive", { method: "POST" }],
    [path + "/2/restore", { method: "POST" }],
  ]);
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [404, "feature_disabled", "Inbox snoozing is turned off.", "Inbox snoozing is turned off.", false],
  [503, "unavailable", "The inbox is unavailable.", "The inbox is unavailable.", true],
] as const)("keeps an inbox row unchanged after %s %s and offers Retry on outage", async (status, code, detail, copy, retry) => {
  const changed = vi.fn();
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  const { client } = mount(<InboxRowActions path={path} id={2} member={false} archived={false} onChanged={changed} />);
  fireEvent.click(screen.getByRole("button", { name: "Archive" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(changed).not.toHaveBeenCalled();
  expect(posted(staffRequest)).toEqual([[path + "/2/archive", { method: "POST" }]]);
});

it("marks all read once and invalidates the staff inbox and unread badge", async () => {
  let read = false;
  let finish!: () => void;
  staffRequest.mockImplementation(async (url, init) => {
    if (url === path + "/read-all" && init?.method === "POST") return new Promise<void>(resolve => { finish = () => { read = true; resolve(); }; });
    if (url === path + "/unread-count") return { count: read ? 0 : 1 };
    if (url === path + "/families") return { families: ["bookings"] };
    return { count: 1, next: null, previous: null, results: [{ id: 2, feature: "bookings", event: "confirmed", title: "Workshop", summary: "", link: "", created_at: when, read_at: read ? when : null }] };
  });
  const { invalidate } = mount(<MemoryRouter><PersonalInbox makerspaceId={7} /></MemoryRouter>);
  const mark = await screen.findByRole("button", { name: "Mark all read" });
  await waitFor(() => { expect(mark).toBeEnabled(); expect(mark).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(mark);
  await waitFor(() => expect(mark).toBeDisabled());
  fireEvent.click(mark);
  expect(posted(staffRequest)).toEqual([[path + "/read-all", { method: "POST" }]]);
  finish();
  expect(await screen.findByText("(0 unread)")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: inboxUnreadKey(7, "staff") });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notifications-inbox", 7, "staff", personalRecipientKey()] });
  expect(memberRequest).not.toHaveBeenCalled();
});

const cell = { feature: "bookings", channel: "email", enabled: true, available: true, daily_digest: false, mandatory_events: [] };
const preferenceRoute = "/notifications/preferences/2";

it("guards a pending preference write and adopts the returned cell in its recipient cache", async () => {
  let finish!: (data: unknown) => void;
  memberRequest.mockImplementation(async (_path, init) => init?.method === "PATCH"
    ? new Promise(resolve => { finish = resolve; }) : { cells: [cell] });
  const { client } = mount(<PreferenceCentre makerspaceId={2} digests />);
  const control = await screen.findByRole("checkbox", { name: "Bookings Daily digest for optional emails" });
  fireEvent.click(control);
  await waitFor(() => expect(control).toBeDisabled());
  fireEvent.click(control);
  expect(memberRequest.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual([[preferenceRoute, {
    method: "PATCH", body: '{"feature":"bookings","channel":"email","enabled":true,"daily_digest":true}',
  }]]);
  const updated = { cells: [{ ...cell, daily_digest: true }] };
  finish(updated);
  await waitFor(() => expect(control).toBeChecked());
  expect(client.getQueryData(["notifications-preferences", 2, personalRecipientKey()])).toEqual(updated);
});

it.each([
  [400, undefined, { daily_digest: ["Daily digests are disabled or this is not an email channel."] }, "Daily digests are disabled or this is not an email channel.", false],
  [404, "feature_disabled", { detail: "Member preferences are turned off." }, "Member preferences are turned off.", false],
  [503, "unavailable", { detail: "Preferences are unavailable." }, "Preferences are unavailable.", true],
] as const)("keeps a saved preference on %s %s and offers Retry only for the outage", async (status, code, body, copy, retry) => {
  memberRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "PATCH") throw apiError(status, { ...body, code });
    return { cells: [cell] };
  });
  const { client } = mount(<PreferenceCentre makerspaceId={2} digests />);
  const control = await screen.findByRole("checkbox", { name: "Bookings Daily digest for optional emails" });
  fireEvent.click(control);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(control).not.toBeChecked();
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

function unsubscribe() {
  return mount(<MemoryRouter initialEntries={["/unsubscribe/abc:def"]}><Routes>
    <Route path="/unsubscribe/:token" element={<UnsubscribePage />} /><Route path="/" element={<h1>Home</h1>} />
  </Routes></MemoryRouter>);
}

it("leaves email preferences untouched when the recipient keeps getting messages", async () => {
  unsubscribe();
  fireEvent.click(screen.getByRole("link", { name: "Keep getting them" }));
  expect(await screen.findByRole("heading", { name: "Home" })).toBeVisible();
  expect(publicV1Request).not.toHaveBeenCalled();
});

it("uses canonical copy and offers no Retry on a concealed unsubscribe link", async () => {
  publicV1Request.mockRejectedValue(apiError(404, { code: "not_found", detail: "Not found." }));
  const { client } = unsubscribe();
  fireEvent.click(screen.getByRole("button", { name: "Unsubscribe" }));
  // A concealed link reads like any dead link: the page never echoes the server's words or hints the token exists.
  expect(await screen.findByRole("heading", { name: "This link didn't work" })).toBeVisible();
  expect(screen.getByText("The link may have expired or this space no longer offers email choices. You can change email settings from your account instead.")).toBeVisible();
  expect(screen.queryByText("Not found.")).not.toBeInTheDocument();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(publicV1Request).toHaveBeenCalledExactlyOnceWith("/notifications/unsubscribe/abc%3Adef", {
    method: "POST", body: '{"List-Unsubscribe":"One-Click"}',
  });
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [503, "unavailable", "The inbox is unavailable.", "The inbox is unavailable.", true],
] as const)("shows mark-read failure %s %s and retains the unread badge", async (status, code, detail, copy, retry) => {
  memberRequest.mockImplementation(async (url, init) => {
    if (init?.method === "POST") throw apiError(status, { code, detail });
    if (url.endsWith("/unread-count")) return { count: 1 };
    if (url.endsWith("/families")) return { families: ["bookings"] };
    return { count: 1, next: null, previous: null, results: [{ id: 2, feature: "bookings", event: "confirmed", title: "Workshop", summary: "", link: "", created_at: when, read_at: null }] };
  });
  const { client, invalidate } = mount(<MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Mark read" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.getByText("(1 unread)")).toBeVisible();
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(posted(memberRequest)).toEqual([[path + "/2/read", { method: "POST" }]]);
});
