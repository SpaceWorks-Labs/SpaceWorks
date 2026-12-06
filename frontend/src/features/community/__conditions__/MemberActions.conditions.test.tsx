import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../lib/api";
import { communityKeys } from "../api";
import { MemberLostFound } from "../lostFound/MemberLostFound";
import { JoinButton } from "../member/JoinButton";
import { VolunteerLog } from "../member/VolunteerLog";
import { noticeKeys, type SpaceNotice } from "../notices/api";
import { SpaceNoticeBoard } from "../notices/SpaceNoticeBoard";
import { MemberPausePanel } from "../pause/MemberPausePanel";

vi.mock("../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(),
}));

const base = "/member/makerspaces/3";
const unavailable = () => new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
const canonical = "This item doesn't exist or you can't access it.";
beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return invalidate;
}

it.each([
  [404, "source_not_found", "That event ticket or guest pass is not yours.", "We couldn't find that ticket or pass on your account."],
  [404, "not_found", "Not found.", canonical],
  [404, "feature_disabled", "membership.join_funnel is turned off for this makerspace.", "membership.join_funnel is turned off for this makerspace."],
  [409, "already_member", "You are already a member of this space.", "You're already a member here, so you don't need a pass."],
] as const)("explains the %s %s join lookup refusal without Retry", async (status, code, detail, copy) => {
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(memberRequest).mockRejectedValue(error);
  const invalidate = mount(<JoinButton makerspaceId={3} source={{ registration_id: 4 }} memberHref="/member" />);
  fireEvent.click(screen.getByRole("button", { name: "Join as a member" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(memberRequest).toHaveBeenCalledExactlyOnceWith(base + "/join-prefill?registration_id=4");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Continue to the membership request" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("repeats the same private prefill lookup after an outage", async () => {
  vi.mocked(memberRequest).mockRejectedValueOnce(unavailable()).mockResolvedValueOnce({
    name: "Alex", email: "", phone: "", source: "guest_pass", source_ref: 8, source_label: "Day pass",
  });
  const invalidate = mount(<JoinButton makerspaceId={3} source={{ guest_pass_id: 8 }} memberHref="/member" />);
  fireEvent.click(screen.getByRole("button", { name: "Join as a member" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("link", { name: "Continue to the membership request" })).toHaveAttribute("href", "/member#join-membership");
  const path = base + "/join-prefill?guest_pass_id=8";
  expect(vi.mocked(memberRequest).mock.calls).toEqual([[path], [path]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("puts invalid volunteer dates on the Day field and retains the draft", async () => {
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === base + "/volunteer-hours" && options?.method === "POST") {
      throw new StructuredApiError(400, { worked_on: ["Hours cannot be logged for a future day."] });
    }
    return [];
  });
  const invalidate = mount(<VolunteerLog makerspaceId={3} />);
  fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "45" } });
  const day = screen.getByLabelText("Day");
  fireEvent.change(day, { target: { value: "2099-12-03" } });
  fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
  await waitFor(() => expect(day).toHaveAccessibleDescription("Hours cannot be logged for a future day."));
  expect(day).toHaveValue("2099-12-03");
  expect(screen.getByLabelText("Minutes")).toHaveValue(45);
  expect(memberRequest).toHaveBeenCalledWith(base + "/volunteer-hours", { method: "POST",
    body: JSON.stringify({ minutes: 45, worked_on: "2099-12-03", description: "" }) });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("logs volunteer hours once while pending and refreshes only the member's hours", async () => {
  let resolve: () => void = () => { throw new Error("Log has not started"); };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === base + "/volunteer-hours" && options?.method === "POST") {
      return new Promise((done) => { resolve = () => done({}); });
    }
    return [];
  });
  const invalidate = mount(<VolunteerLog makerspaceId={3} />);
  fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "45" } });
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-11-03" } });
  fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
  const pending = await screen.findByRole("button", { name: "Sending…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Log volunteer hours" }));
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([
    [base + "/volunteer-hours", { method: "POST", body: JSON.stringify({ minutes: 45, worked_on: "2026-11-03", description: "" }) }],
  ]);
  resolve();
  await waitFor(() => expect(invalidate.mock.calls).toEqual([[{ queryKey: communityKeys.myHours(3) }]]));
});

const item = { id: 1, description: "Blue hoodie", details: "", found_on: "2026-11-18",
  found_location: "", claim_pending: false, my_claim_pending: false };
const lost = base + "/lost-found";
it("cancels a lost property claim and refreshes once after submitting it", async () => {
  let asked = false;
  let resolve: () => void = () => { throw new Error("Claim has not started"); };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === lost + "?page=1" && !options) return {
      count: 1, results: [{ ...item, claim_pending: asked, my_claim_pending: asked }],
    };
    if (path === lost + "/1/claim-request" && options?.method === "POST") return new Promise((done) => {
      resolve = () => { asked = true; done({}); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MemberLostFound makerspaceId={3} />);
  const claim = await screen.findByRole("button", { name: "This is mine: Blue hoodie" });
  fireEvent.click(claim);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([]);
  fireEvent.click(claim);
  fireEvent.change(screen.getByLabelText("How can staff tell it is yours? (optional)"), { target: { value: "marked inside" } });
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(screen.getByRole("form", { name: "Claim Blue hoodie" }));
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([
    [lost + "/1/claim-request", { method: "POST", body: JSON.stringify({ note: "marked inside" }) }],
  ]);
  resolve();
  expect(await screen.findByText("You asked for this")).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["member", "lost-found", 3] });
});

it("uses canonical copy when the claim target becomes concealed", async () => {
  const error = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === lost + "?page=1" && !options) return { count: 1, results: [item] };
    if (path === lost + "/1/claim-request" && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MemberLostFound makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "This is mine: Blue hoodie" }));
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  expect(await screen.findByText(canonical)).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

const notice: SpaceNotice = { id: 5, label: "space_notice", title: "Laser back", body: "", link_url: "",
  link_label: "", pinned: false, starts_at: "2026-11-18T00:00:00Z", ends_at: null, has_image: false, image_alt: "" };

it("retries a failed notice dismissal and refreshes only the member board", async () => {
  const list = base + "/space-notices";
  const path = list + "/5/dismiss";
  let attempts = 0;
  vi.mocked(memberRequest).mockImplementation(async (url, options) => {
    if (url === list && !options) return attempts === 2 ? [] : [notice];
    if (url === path && options?.method === "POST") {
      if (++attempts === 1) throw unavailable();
      return undefined;
    }
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<SpaceNoticeBoard makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Dismiss notice: Laser back" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.queryByText("Laser back")).not.toBeInTheDocument());
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([
    [path, { method: "POST", body: undefined }], [path, { method: "POST", body: undefined }],
  ]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: noticeKeys.member(3) });
});

it("explains that only staff can resume a pause they imposed", async () => {
  const path = base + "/membership-pause";
  const detail = "Staff paused this membership, so only staff can resume it.";
  const error = new StructuredApiError(403, { code: "pause_imposed_by_staff", detail });
  vi.mocked(memberRequest).mockImplementation(async (url, options) => {
    if (url === path && options?.method === "DELETE") throw error;
    if (url === path && !options) return { pause: { resume_at: "2026-12-20T00:00:00Z", requested_by_member: false }, can_start: false };
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<MemberPausePanel makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Resume now" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(error).toMatchObject({ status: 403, code: "pause_imposed_by_staff" });
  expect(memberRequest).toHaveBeenCalledWith(path, { method: "DELETE", body: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  [403, "membership_required", "Volunteer hours belong to an active member of this space.",
    "This needs an active membership of this space. Join or renew from your member area, or ask space staff if you think your membership should be active."],
  [404, "feature_disabled", "membership.volunteer_credit is turned off for this makerspace.",
    "membership.volunteer_credit is turned off for this makerspace."],
] as const)("explains the %s %s volunteer log refusal without Retry", async (status, code, detail, copy) => {
  const path = base + "/volunteer-hours";
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(memberRequest).mockImplementation(async (url, options) => {
    if (url === path && options?.method === "POST") throw error;
    if ((url === path || url === base + "/volunteer-credits") && !options) return [];
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<VolunteerLog makerspaceId={3} />);
  fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "45" } });
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-11-03" } });
  fireEvent.click(screen.getByRole("button", { name: "Send for approval" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(memberRequest).toHaveBeenCalledWith(path, { method: "POST", body: JSON.stringify({
    minutes: 45, worked_on: "2026-11-03", description: "",
  }) });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("keeps a lost property claim note when another member has already asked", async () => {
  const copy = "Someone has already asked for this item; staff will follow up.";
  const error = new StructuredApiError(400, { code: "invalid", detail: copy });
  const path = lost + "/1/claim-request";
  vi.mocked(memberRequest).mockImplementation(async (url, options) => {
    if (url === lost + "?page=1" && !options) return { count: 1, results: [item] };
    if (url === path && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<MemberLostFound makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "This is mine: Blue hoodie" }));
  const note = screen.getByLabelText("How can staff tell it is yours? (optional)");
  fireEvent.change(note, { target: { value: "marked inside" } });
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status: 400, code: "invalid" });
  expect(note).toHaveValue("marked inside");
  expect(memberRequest).toHaveBeenCalledWith(path, { method: "POST", body: JSON.stringify({ note: "marked inside" }) });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("uses canonical copy when a notice expires before dismissal", async () => {
  const path = base + "/space-notices";
  const error = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(memberRequest).mockImplementation(async (url, options) => {
    if (url === path && !options) return [notice];
    if (url === path + "/5/dismiss" && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + url);
  });
  const invalidate = mount(<SpaceNoticeBoard makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Dismiss notice: Laser back" }));
  expect(await screen.findByText(canonical)).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "not_found" });
  expect(memberRequest).toHaveBeenCalledWith(path + "/5/dismiss", { method: "POST", body: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});
