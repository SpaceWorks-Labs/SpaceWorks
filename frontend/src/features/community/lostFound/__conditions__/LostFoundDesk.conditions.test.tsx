import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { lostFoundKeys, type StaffItem } from "../api";
import { LostFoundDesk } from "../LostFoundDesk";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const base = "/admin/makerspaces/3/lost-found";
const list = base + "?status=found&page=1";
const item: StaffItem = { id: 1, description: "Red scarf", details: "", found_on: "2026-11-18", found_location: "",
  status: "found", claim_requested_by: null, claim_requested_by_name: "", claim_requested_at: null, claim_note: "",
  claimed_by: null, claimed_by_label: "", claimed_at: null, disposed_at: null, disposal_note: "", created_at: "2026-11-18T00:00:00Z" };

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><LostFoundDesk makerspaceId={3} /></QueryClientProvider>);
  return invalidate;
}
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method);

it("lets staff cancel a visitor handover and writes the trimmed collector name on confirmation", async () => {
  let handed = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === list && !options) return { count: handed ? 0 : 1, results: handed ? [] : [item] };
    if (path === base + "/1/claim" && options?.method === "POST") { handed = true; return {}; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount();
  const launch = await screen.findByRole("button", { name: "Hand over to someone else: Red scarf" });
  fireEvent.click(launch);
  expect(screen.getByText("This records who collected the item and closes it in lost and found.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Hand over" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(launch);
  fireEvent.change(screen.getByLabelText("Collected by (name)"), { target: { value: " Alex Guest " } });
  fireEvent.click(screen.getByRole("button", { name: "Hand over" }));
  expect(await screen.findByText("Nothing here.")).toBeVisible();
  expect(writes()).toEqual([[base + "/1/claim", { method: "POST", body: JSON.stringify({ claimed_by_name: "Alex Guest" }) }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: lostFoundKeys.all(3) });
});

it("logs a found item with trimmed details and refreshes the staff history", async () => {
  let logged = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === list && !options) return { count: logged ? 1 : 0, results: logged ? [item] : [] };
    if (path === base && options?.method === "POST") { logged = true; return item; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount();
  fireEvent.change(await screen.findByLabelText("What was found"), { target: { value: " Red scarf " } });
  fireEvent.change(screen.getByLabelText("Where (optional)"), { target: { value: " Front bench " } });
  fireEvent.change(screen.getByLabelText("Identifying details (optional)"), { target: { value: " Wool " } });
  fireEvent.click(screen.getByRole("button", { name: "Log item" }));
  expect(await screen.findByText("Red scarf")).toBeVisible();
  expect(writes()).toEqual([[base, { method: "POST", body: JSON.stringify({
    description: "Red scarf", found_location: "Front bench", details: "Wool",
  }) }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: lostFoundKeys.all(3) });
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action."],
  [404, "feature_disabled", "membership.lost_found is turned off for this makerspace."],
] as const)("shows a %s %s lost and found desk refusal with no edit controls", async (status, code, detail) => {
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount();
  expect(await screen.findByText(detail)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(list);
  expect(screen.queryByRole("button", { name: "Log item" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
