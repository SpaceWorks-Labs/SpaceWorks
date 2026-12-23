import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob, StructuredApiError } from "../../../lib/api";
import { communityKeys } from "../api";
import { lostFoundKeys, type StaffItem } from "../lostFound/api";
import { LostFoundDesk } from "../lostFound/LostFoundDesk";
import type { StaffNotice } from "../notices/api";
import { NoticeDesk } from "../notices/NoticeDesk";
import { NoticeImageControls } from "../notices/NoticeImageControls";
import { PauseDesk } from "../pause/PauseDesk";
import { StaffMemberPause } from "../pause/StaffMemberPause";
import { VolunteerCredits } from "../staff/VolunteerCredits";
import { VolunteerQueue } from "../staff/VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn(), staffRequestBlob: vi.fn(),
}));

const base = "/admin/makerspaces/3";
const lost = base + "/lost-found";
const notices = base + "/space-notices";
const pauseList = base + "/membership-pauses?page=1";
const pause = base + "/memberships/12/pause";
const memberPauseList = base + "/membership-pauses?status=active&membership=12";
const credits = base + "/volunteer-credits?page=1";
const hours = base + "/volunteer-hours";
const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
const item: StaffItem = { id: 1, description: "Blue hoodie", details: "", found_on: "2026-11-18", found_location: "",
  status: "found", claim_requested_by: 7, claim_requested_by_name: "Alex", claim_requested_at: "2026-11-21T00:00:00Z", claim_note: "",
  claimed_by: null, claimed_by_label: "", claimed_at: null, disposed_at: null, disposal_note: "", created_at: "2026-11-18T00:00:00Z" };
const notice: StaffNotice = { id: 5, title: "Laser back", body: "", link_url: "", link_label: "", pinned: false,
  starts_at: "2026-11-18T00:00:00Z", ends_at: null, has_image: false, image_alt: "", audience: "members",
  status: "live", removed_at: null, announced_at: null, created_at: "2026-11-18T00:00:00Z",
  updated_at: "2026-11-18T00:00:00Z", created_by_name: "Ada", dismissed_count: 0 };
const pauseRow = { id: 4, membership: 12, member_name: "Sam Young", status: "active", starts_at: "2026-11-20T09:00:00Z",
  resume_at: "2026-12-20T00:00:00Z", resumed_at: null, shifted_seconds: null, reason: "Travelling", requested_by_member: false };
const credit = { id: 5, member: 9, member_name: "Ada Lovelace", kind: "discount", amount: "5.00", days: 0, currency: "EUR",
  status: "available", minutes_converted: 120, applied_payment: null, applied_amount: null, applied_at: null, created_at: "2026-11-01T00:00:00Z" };

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequestBlob).mockReset();
});

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return invalidate;
}
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method);

it.each([
  ["Dispose of Blue hoodie", "Dispose", "/dispose", JSON.stringify({ note: "" }),
    "Alex has asked for this item and is still waiting for an answer. Disposing of it closes it for good. You cannot undo this here."],
  ["Decline claim: Blue hoodie", "Decline claim", "/claim/decline", undefined,
    "This clears the request and lets someone else claim the item."],
  ["Hand over to Alex: Blue hoodie", "Hand over", "/claim", "{}",
    "This records who collected the item and closes it in lost and found."],
] as const)("confirms %s, cancels without a write and refreshes the desk after success", async (label, confirm, suffix, body, consequence) => {
  const path = lost + "/1" + suffix;
  let updated = false;
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (url === lost + "?status=found&page=1" && !options) return page(updated ? [] : [item]);
    if (url === path && options?.method === "POST") { updated = true; return {}; }
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<LostFoundDesk makerspaceId={3} />);
  const button = await screen.findByRole("button", { name: label });
  fireEvent.click(button);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText(consequence)).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(button);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: confirm }));
  expect(await screen.findByText("Nothing here.")).toBeVisible();
  expect(writes()).toEqual([[path, { method: "POST", body }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: lostFoundKeys.all(3) });
});

it("keeps a stale lost property action in the dialog with exact refusal copy", async () => {
  const error = new StructuredApiError(400, { code: "invalid", detail: "This item has already been claimed." });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === lost + "?status=found&page=1" && !options) return page([item, { ...item, id: 2, description: "Red scarf", status: "claimed" }]);
    if (path === lost + "/1/dispose" && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<LostFoundDesk makerspaceId={3} />);
  const dispose = await screen.findByRole("button", { name: "Dispose of Blue hoodie" });
  expect(screen.queryByRole("button", { name: "Dispose of Red scarf" })).not.toBeInTheDocument();
  fireEvent.click(dispose);
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Dispose" }));
  expect(await dialog.findByText("This item has already been claimed.")).toBeVisible();
  expect(error).toMatchObject({ status: 400, code: "invalid" });
  expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("removes a notice only after confirmation and refreshes the staff pages", async () => {
  let removed = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === notices + "?page=1" && !options) return page([removed ? { ...notice, status: "removed" } : notice]);
    if (path === notices + "/5" && options?.method === "DELETE") { removed = true; return {}; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<NoticeDesk makerspaceId={3} />);
  const remove = await screen.findByRole("button", { name: "Remove notice: Laser back" });
  fireEvent.click(remove);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The notice stops showing immediately and stays in history. You cannot restore it here.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(remove);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
  expect(await screen.findByText("Removed")).toBeVisible();
  expect(writes()).toEqual([[notices + "/5", { method: "DELETE", body: undefined }]]);
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: ["notices", 3, "staff"] }], [{ queryKey: ["member", "notices", 3] }], [{ queryKey: ["public", "notices"] }],
  ]);
});

it("confirms notice picture removal and leaves the notice itself in place", async () => {
  vi.mocked(staffRequestBlob).mockRejectedValue(new StructuredApiError(404, { code: "not_found" }));
  vi.mocked(staffRequest).mockResolvedValue({});
  const changed = vi.fn();
  mount(<NoticeImageControls makerspaceId={3} notice={{ ...notice, has_image: true }} onChanged={changed} />);
  const button = screen.getByRole("button", { name: "Remove picture" });
  fireEvent.click(button);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The notice will stay visible without its picture. You can upload another picture later.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(button);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove picture" }));
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  expect(writes()).toEqual([[notices + "/5/image", { method: "DELETE", body: undefined }]]);
});

it("retries a roster resume without replaying another membership and refreshes the staff lists", async () => {
  let attempts = 0;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === pauseList && !options) return page([{ ...pauseRow, status: attempts === 2 ? "resumed" : "active" }]);
    if (path === pause && options?.method === "DELETE") {
      if (++attempts === 1) throw new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
      return {};
    }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<PauseDesk makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Resume now: Sam Young" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Resumed")).toBeVisible();
  const request = [pause, { method: "DELETE", body: undefined }];
  expect(writes()).toEqual([request, request]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["pauses", 3, "staff"] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["members", 3] });
});

it("posts the picked staff pause and refreshes pauses, memberships and payments", async () => {
  let paused = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === memberPauseList && !options) return page(paused ? [pauseRow] : []);
    if (path === pause && options?.method === "POST") { paused = true; return pauseRow; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<StaffMemberPause makerspaceId={3} membershipId={12} features={["membership.freeze"]} />);
  fireEvent.change(await screen.findByLabelText("Resumes on"), { target: { value: "2099-12-20" } });
  fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: " Away " } });
  fireEvent.click(screen.getByRole("button", { name: "Pause membership" }));
  expect(await screen.findByRole("button", { name: "Resume now" })).toBeVisible();
  expect(writes()).toEqual([[pause, { method: "POST", body: JSON.stringify({ resume_on: "2099-12-20", reason: "Away" }) }]]);
  for (const queryKey of [["pauses", 3, "staff"], ["members", 3], ["payments", 3]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});

it("confirms voiding an available volunteer credit and refreshes the queue after one write", async () => {
  let voided = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === credits && !options) return page([voided ? { ...credit, status: "void" } : credit]);
    if (path === base + "/volunteer-credits/5/void" && options?.method === "POST") { voided = true; return {}; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<VolunteerCredits makerspaceId={3} />);
  const button = await screen.findByRole("button", { name: "Void" });
  fireEvent.click(button);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The credit will stay in history and can no longer be applied to a charge.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(button);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Void" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Void" })).not.toBeInTheDocument());
  expect(writes()).toEqual([[base + "/volunteer-credits/5/void", { method: "POST", body: JSON.stringify({ reason: "" }) }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: communityKeys.all(3) });
});

it("validates a staff volunteer entry at the field and keeps the member number and minutes", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if ((path === hours + "?status=pending&page=1" || path === credits) && !options) return page([]);
    if (path === hours && options?.method === "POST") throw new StructuredApiError(400, {
      worked_on: ["Hours cannot be logged for a future day."],
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<VolunteerQueue makerspaceId={3} />);
  fireEvent.change(await screen.findByLabelText("Member's account number"), { target: { value: "9" } });
  fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "30" } });
  const day = screen.getByLabelText("Day");
  fireEvent.change(day, { target: { value: "2099-12-03" } });
  fireEvent.click(screen.getByRole("button", { name: "Log hours" }));
  await waitFor(() => expect(day).toHaveAccessibleDescription("Hours cannot be logged for a future day."));
  // One write, carrying an idempotency key so a retried click cannot log the hours twice.
  expect(writes()).toEqual([[hours, { method: "POST", body: JSON.stringify({
    member_id: 9, minutes: 30, worked_on: "2099-12-03", description: "",
  }), headers: { "Idempotency-Key": expect.stringMatching(/\S/) } }]]);
  expect(screen.getByLabelText("Member's account number")).toHaveValue("9");
  expect(screen.getByLabelText("Minutes")).toHaveValue(30);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("edits a notice once while pending and refreshes the staff pages", async () => {
  const next = { ...notice, title: "Laser ready" };
  let edited = false;
  let resolve: () => void = () => { throw new Error("Edit has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === notices + "?page=1" && !options) return page([edited ? next : notice]);
    if (path === notices + "/5" && options?.method === "PATCH") return new Promise((done) => {
      resolve = () => { edited = true; done(next); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<NoticeDesk makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Edit" }));
  const form = screen.getByRole("form", { name: "Edit notice" });
  fireEvent.change(within(form).getByLabelText("Title"), { target: { value: " Laser ready " } });
  fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
  expect(await within(form).findByRole("button", { name: "Saving…" })).toBeDisabled();
  fireEvent.submit(form);
  expect(writes()).toEqual([[notices + "/5", { method: "PATCH", body: expect.any(String) }]]);
  // "Shows from" was left blank, which means now on an edit too, so the start is sent rather than left as it was.
  expect(JSON.parse(String(writes()[0][1]?.body))).toEqual({ title: "Laser ready", body: "", link_url: "", link_label: "", pinned: false,
    audience: "members", starts_at: expect.stringMatching(/^\d{4}-\d{2}-\d{2}T/), ends_at: null });
  resolve();
  expect(await screen.findByText("Laser ready")).toBeVisible();
  expect(invalidate.mock.calls).toEqual([
    [{ queryKey: ["notices", 3, "staff"] }], [{ queryKey: ["member", "notices", 3] }], [{ queryKey: ["public", "notices"] }],
  ]);
});

it("uploads a notice picture once with the exact multipart values and refreshes the parent", async () => {
  let resolve: () => void = () => { throw new Error("Upload has not started"); };
  vi.mocked(staffRequest).mockImplementation((path, options) => {
    expect(path).toBe(notices + "/5/image");
    expect(options?.method).toBe("POST");
    return new Promise((done) => { resolve = () => done({}); });
  });
  const changed = vi.fn();
  mount(<NoticeImageControls makerspaceId={3} notice={notice} onChanged={changed} />);
  const form = screen.getByRole("form", { name: "Picture for Laser back" });
  const file = new File(["image"], "laser.png", { type: "image/png" });
  fireEvent.change(within(form).getByLabelText("Add a picture (optional)"), { target: { files: [file] } });
  fireEvent.change(within(form).getByLabelText("Picture description"), { target: { value: " Laser cutter " } });
  fireEvent.click(within(form).getByRole("button", { name: "Upload picture" }));
  expect(await within(form).findByRole("button", { name: "Uploading…" })).toBeDisabled();
  fireEvent.submit(form);
  expect(writes()).toHaveLength(1);
  const body = writes()[0]?.[1]?.body;
  expect(body).toBeInstanceOf(FormData);
  expect(Array.from((body as FormData).keys())).toEqual(["file", "alt_text"]);
  expect((body as FormData).get("file")).toMatchObject({ name: "laser.png", type: "image/png", size: 5 });
  expect((body as FormData).get("alt_text")).toBe("Laser cutter");
  resolve();
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
});

it("imports verified shifts exactly once and invalidates the staff community queries", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if ((path === hours + "?status=pending&page=1" || path === credits) && !options) return page([]);
    if (path === hours + "/import-event-shifts" && options?.method === "POST") return { created: 3 };
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<VolunteerQueue makerspaceId={3} />);
  const importShifts = screen.getByRole("button", { name: "Offer verified event shifts" });
  await waitFor(() => { expect(importShifts).toBeEnabled(); expect(importShifts).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(importShifts);
  expect(await screen.findByText("3 shift entries added for approval.")).toBeVisible();
  expect(writes()).toEqual([[hours + "/import-event-shifts", { method: "POST", body: "{}" }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: communityKeys.all(3) });
});
