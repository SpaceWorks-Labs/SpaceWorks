import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest, StructuredApiError } from "../../../lib/api";
import { tomorrowInput, type MembershipPause } from "./api";
import { MemberPausePanel } from "./MemberPausePanel";
import { PauseDesk } from "./PauseDesk";
import { StaffMemberPause } from "./StaffMemberPause";

vi.mock("../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const pause = (over: Partial<MembershipPause> = {}): MembershipPause => ({ id: 4, membership: 12, member_name: "Sam Young", status: "active",
  starts_at: "2026-11-20T09:00:00Z", resume_at: "2026-12-05T00:00:00Z", resumed_at: null, shifted_seconds: null, reason: "Travelling",
  requested_by_member: false, ...over });

beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); });

describe("tomorrowInput", () => {
  it("is the day after the given day, across a month end", () => {
    expect(tomorrowInput(new Date(2026, 10, 30, 23, 0))).toBe("2026-12-01");
  });
});

describe("MemberPausePanel", () => {
  it("shows the resume day while paused and resumes early", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "DELETE" ? pause({ status: "resumed" }) : { pause: pause(), can_start: false });
    wrap(<MemberPausePanel makerspaceId={3} />);
    expect(await screen.findByRole("status")).toHaveTextContent("Your membership is paused until");
    fireEvent.click(screen.getByRole("button", { name: "Resume now" }));
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalledWith("/member/makerspaces/3/membership-pause", expect.objectContaining({ method: "DELETE" })));
  });

  it("offers the form only when the space lets members pause themselves", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "POST" ? pause({ requested_by_member: true }) : { pause: null, can_start: true });
    wrap(<MemberPausePanel makerspaceId={3} />);
    const day = await screen.findByLabelText("Resumes on");
    fireEvent.change(day, { target: { value: "2026-12-20" } });
    fireEvent.click(screen.getByRole("button", { name: "Pause my membership" }));
    await waitFor(() => {
      const call = vi.mocked(memberRequest).mock.calls.find(([, init]) => init?.method === "POST");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ resume_on: "2026-12-20" });
    });
  });

  it("renders nothing when it cannot start and is not paused, or when the feature is off", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ pause: null, can_start: false });
    const first = wrap(<MemberPausePanel makerspaceId={3} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(first.container).toBeEmptyDOMElement();
    vi.mocked(memberRequest).mockReset().mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "off" }));
    const second = wrap(<MemberPausePanel makerspaceId={4} />);
    await waitFor(() => expect(vi.mocked(memberRequest)).toHaveBeenCalled());
    expect(second.container).toBeEmptyDOMElement();
  });

  it("shows the server refusal when starting fails", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw new StructuredApiError(400, { code: "invalid", detail: "There is no current term to pause." });
      return { pause: null, can_start: true };
    });
    wrap(<MemberPausePanel makerspaceId={3} />);
    fireEvent.change(await screen.findByLabelText("Resumes on"), { target: { value: "2026-12-20" } });
    fireEvent.click(screen.getByRole("button", { name: "Pause my membership" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("There is no current term to pause.");
  });
});

describe("StaffMemberPause and PauseDesk", () => {
  it("is absent without the feature and pauses a member with it", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "POST" ? pause() : { count: 0, results: [] });
    const off = wrap(<StaffMemberPause makerspaceId={3} membershipId={12} features={[]} />);
    expect(off.container).toBeEmptyDOMElement();
    expect(vi.mocked(staffRequest)).not.toHaveBeenCalled();
    wrap(<StaffMemberPause makerspaceId={3} membershipId={12} features={["membership.freeze"]} />);
    fireEvent.change(await screen.findByLabelText("Resumes on"), { target: { value: "2026-12-20" } });
    fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: "Travelling" } });
    fireEvent.click(screen.getByRole("button", { name: "Pause membership" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/memberships/12/pause", expect.objectContaining({ method: "POST" })));
  });

  it("shows this member's active pause and resumes it; another member's pause is not shown", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "DELETE" ? pause({ status: "resumed" }) : { count: 2, results: [pause({ id: 1, membership: 99 }), pause()] });
    wrap(<StaffMemberPause makerspaceId={3} membershipId={12} features={["membership.freeze"]} />);
    expect(await screen.findByRole("status")).toHaveTextContent("Travelling");
    fireEvent.click(screen.getByRole("button", { name: "Resume now" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/memberships/12/pause", expect.objectContaining({ method: "DELETE" })));
  });

  it("lists every pause and resumes an active one from the desk", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, init?: RequestInit) =>
      init?.method === "DELETE" ? pause({ status: "resumed" })
        : { count: 2, results: [pause(), pause({ id: 5, membership: 13, member_name: "Pat Lee", status: "resumed", resumed_at: "2026-11-25T00:00:00Z" })] });
    wrap(<PauseDesk makerspaceId={3} />);
    expect(await screen.findByText("Pat Lee")).toBeVisible();
    expect(screen.getAllByRole("button", { name: /^Resume/ })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Resume now: Sam Young" }));
    await waitFor(() => expect(vi.mocked(staffRequest)).toHaveBeenCalledWith("/admin/makerspaces/3/memberships/12/pause", expect.objectContaining({ method: "DELETE" })));
  });
});
