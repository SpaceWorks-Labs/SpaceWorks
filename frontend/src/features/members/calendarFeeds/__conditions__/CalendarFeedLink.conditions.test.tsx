import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { CalendarFeedLink } from "../CalendarFeedLink";
import { personalFeed } from "../calendarFeedsApi";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

vi.mock("../../../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../../../lib/api/sessionTokens", async (original) => ({
  ...await original<typeof import("../../../../lib/api/sessionTokens")>(), getSessionOwner: () => "1",
}));

const path = "/member/makerspaces/5/calendar-feeds/shifts/";
const state = { enabled: true, token_hint: "old.ics" };
const node = <CalendarFeedLink title="My shifts" description="your shifts" endpoint={personalFeed(5, "shifts")} />;

it("rotates once, keeps the new credential out of the cache and revokes on confirmation", async () => {
  const issued = { feed_url: "https://files.example.test/private.ics", token_hint: "new.ics" };
  let data: { enabled: boolean; token_hint: string | null } = state;
  let finish!: () => void;
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") {
      await new Promise<void>(resolve => { finish = resolve; });
      data = { enabled: true, token_hint: issued.token_hint };
      return issued;
    }
    if (init?.method === "DELETE") { data = { enabled: false, token_hint: null }; return; }
    return data;
  });
  const client = show(node);
  fireEvent.click(await screen.findByRole("button", { name: "Rotate link" }));
  let dialog = screen.getByRole("dialog", { name: "Replace private link?" });
  expect(within(dialog).getByText("This replaces your private calendar link. The old link stops working immediately and cannot be restored. Anyone with the new link can see your shifts.")).toBeVisible();
  const confirm = within(dialog).getByRole("button", { name: "Yes, replace link" });
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(confirm);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[path, { method: "POST", body: "{}" }]]);
  finish();
  expect(await screen.findByLabelText("My shifts subscription link")).toHaveValue(issued.feed_url);
  await waitFor(() => expect(client.getQueryData(["member-calendar-feed", 5, "shifts", "person", "1"])).toEqual(data));
  fireEvent.click(screen.getByRole("button", { name: "Revoke link" }));
  dialog = screen.getByRole("dialog", { name: "Revoke private link?" });
  expect(within(dialog).getByText("Anyone using the private link for My shifts loses access immediately. The old link cannot be restored.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Revoke link" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Yes, revoke link" }));
  expect(await screen.findByRole("button", { name: "Create link" })).toBeEnabled();
  expect(screen.queryByLabelText("My shifts subscription link")).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([[path, { method: "DELETE" }]]);
});

it("leaves the private feed disabled when its feature is off", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "This calendar is not available here." }));
  show(node);
  expect(await screen.findByText("This calendar is not available here.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Create link" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[path]]);
});

it("shows the feed permission refusal and only offers Retry on an outage", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return state;
    if (++attempts === 1) throw new StructuredApiError(503, { detail: "Calendar service is unavailable." });
    throw new StructuredApiError(403, { code: "permission_denied", detail: "An active account in good standing is required." });
  });
  show(node);
  fireEvent.click(await screen.findByRole("button", { name: "Revoke link" }));
  const dialog = screen.getByRole("dialog", { name: "Revoke private link?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Yes, revoke link" }));
  expect(await within(dialog).findByText("Calendar service is unavailable.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await within(dialog).findByText("An active account in good standing is required.")).toBeVisible();
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual(Array.from({ length: 2 }, () => [path, { method: "DELETE" }]));
});
