import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, staffRequest, StructuredApiError } from "../../../../lib/api";
import { pauseKeys, type MembershipPause } from "../api";
import { MemberPausePanel } from "../MemberPausePanel";
import { PauseDesk } from "../PauseDesk";
import { StaffMemberPause } from "../StaffMemberPause";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const own = "/member/makerspaces/3/membership-pause";
const list = "/admin/makerspaces/3/membership-pauses?page=1";
const staff = "/admin/makerspaces/3/memberships/12/pause";
const canonical = "This item doesn't exist or you can't access it.";
const active: MembershipPause = {
  id: 4, membership: 12, member_name: "Sam Young", status: "active", starts_at: "2026-11-20T09:00:00Z",
  resume_at: "2099-12-20T00:00:00Z", resumed_at: null, shifted_seconds: null,
  reason: "Travelling", requested_by_member: true,
};

beforeEach(() => {
  vi.mocked(memberRequest).mockReset();
  vi.mocked(staffRequest).mockReset();
});

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return invalidate;
}

it("starts only one self-service pause per submission and refreshes the member's status", async () => {
  let paused = false;
  let resolve: () => void = () => { throw new Error("Pause has not started"); };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === own && !options) return { pause: paused ? active : null, can_start: !paused };
    if (path === own && options?.method === "POST") return new Promise((done) => {
      resolve = () => { paused = true; done(active); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MemberPausePanel makerspaceId={3} />);
  fireEvent.change(await screen.findByLabelText("Resumes on"), { target: { value: "2099-12-20" } });
  fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: " Holiday " } });
  fireEvent.click(screen.getByRole("button", { name: "Pause my membership" }));
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([
    [own, { method: "POST", body: JSON.stringify({ resume_on: "2099-12-20", reason: "Holiday" }) }],
  ]);
  resolve();
  expect(await screen.findByRole("button", { name: "Resume now" })).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: pauseKeys.mine(3) });
});

it("refreshes an early self-service resume with an exact empty DELETE body", async () => {
  let current = true;
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === own && !options) return { pause: current ? active : null, can_start: !current };
    if (path === own && options?.method === "DELETE") { current = false; return { ...active, status: "resumed" }; }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MemberPausePanel makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Resume now" }));
  expect(await screen.findByRole("button", { name: "Pause my membership" })).toBeVisible();
  expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([[own, { method: "DELETE", body: undefined }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: pauseKeys.mine(3) });
});

const memberList = "/admin/makerspaces/3/membership-pauses?status=active&membership=12";
const panels = [
  { name: "the pause desk", path: list, node: () => <PauseDesk makerspaceId={3} /> },
  { name: "the member terms", path: memberList, node: () => <StaffMemberPause makerspaceId={3} membershipId={12} features={["membership.freeze"]} /> },
];
it.each(panels)("conceals an ended pause on $name without offering Retry", async ({ name, node, path: listPath }) => {
  const error = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === listPath && !options) return { count: 1, results: [active] };
    if (path === staff && options?.method === "DELETE") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(node());
  fireEvent.click(await screen.findByRole("button", { name: name === "the pause desk" ? "Resume now: Sam Young" : "Resume now" }));
  expect(await screen.findByText(canonical)).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "not_found" });
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([[staff, { method: "DELETE", body: undefined }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it.each(panels)("shows a disabled pause feature at $name without mutation controls", async ({ node, path }) => {
  const detail = "membership.freeze is turned off for this makerspace.";
  const error = new StructuredApiError(404, { code: "feature_disabled", detail });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount(node());
  expect(await screen.findByText(detail)).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "feature_disabled" });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path);
  expect(screen.queryByRole("button", { name: /Pause membership|Resume|Retry/ })).not.toBeInTheDocument();
});

it("retries an outage on the staff pause form using the originally submitted values", async () => {
  let attempts = 0;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === memberList && !options) return { count: attempts === 2 ? 1 : 0, results: attempts === 2 ? [active] : [] };
    if (path === staff && options?.method === "POST") {
      if (++attempts === 1) throw new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
      return active;
    }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<StaffMemberPause makerspaceId={3} membershipId={12} features={["membership.freeze"]} />);
  const day = await screen.findByLabelText("Resumes on");
  fireEvent.change(day, { target: { value: "2099-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Pause membership" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(day).toHaveValue("2099-12-20");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("button", { name: "Resume now" })).toBeVisible();
  const request = [staff, { method: "POST", body: JSON.stringify({ resume_on: "2099-12-20" }) }];
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([request, request]);
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["members", 3] }));
});
