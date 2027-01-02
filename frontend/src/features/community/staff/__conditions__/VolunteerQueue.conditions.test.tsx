import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { communityKeys } from "../../api";
import { VolunteerQueue } from "../VolunteerQueue";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const path = "/admin/makerspaces/3/volunteer-hours";
const list = path + "?status=pending&page=1";
const decide = path + "/2/decide";
const credits = "/admin/makerspaces/3/volunteer-credits?page=1";
const entry = { id: 2, member: 9, member_name: "Ada", minutes: 90, worked_on: "2026-11-08",
  description: "", source: "manual", status: "pending", reviewed_at: null, review_note: "", created_at: "2026-11-08T00:00:00Z" };

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><VolunteerQueue makerspaceId={3} /></QueryClientProvider>);
  return invalidate;
}
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method);

it.each([["Approve", true], ["Reject", false]] as const)("sends a single %s decision and refreshes community data", async (label, approve) => {
  let decided = false;
  let resolve: () => void = () => { throw new Error("Decision has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (url === credits && !options) return { count: 0, results: [] };
    if (url === list && !options) return { count: decided ? 0 : 1, results: decided ? [] : [entry] };
    if (url === decide && options?.method === "POST") return new Promise((done) => {
      resolve = () => { decided = true; done({}); };
    });
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount();
  const action = await screen.findByRole("button", { name: label });
  let submit = action;
  if (!approve) {
    fireEvent.click(action);
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Rejected hours stay in the history and do not earn credit.")).toBeVisible();
    fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    expect(writes()).toEqual([]);
    fireEvent.click(action);
    submit = within(screen.getByRole("dialog")).getByRole("button", { name: "Reject" });
  }
  fireEvent.click(submit);
  await waitFor(() => expect(submit).toBeDisabled());
  fireEvent.click(submit);
  expect(writes()).toEqual([[decide, { method: "POST", body: JSON.stringify({ approve, note: "" }) }]]);
  resolve();
  expect(await screen.findByText("Nothing waiting for approval.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: communityKeys.all(3) });
});

it("explains an entry already decided by another reviewer without offering Retry", async () => {
  const error = new StructuredApiError(409, { code: "entry_not_pending", detail: "This entry has already been decided." });
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (url === credits && !options) return { count: 0, results: [] };
    if (url === list && !options) return { count: 1, results: [entry] };
    if (url === decide && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount();
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  expect(await screen.findByText("This entry has already been decided.")).toBeVisible();
  expect(error).toMatchObject({ status: 409, code: "entry_not_pending" });
  expect(writes()).toEqual([[decide, { method: "POST", body: JSON.stringify({ approve: true, note: "" }) }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});
