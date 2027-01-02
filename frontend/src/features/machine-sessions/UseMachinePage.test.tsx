import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { StructuredApiError } from "../../lib/api";
import { NetworkError } from "../../lib/api/errors";
import type { MemberSession, SessionPreview } from "./api";
import { SessionTimerCard } from "./SessionTimerCard";
import { UseMachinePage } from "./UseMachinePage";
import { wokuOff, wokuOn, wokus } from "../../test/woku";

const api = vi.hoisted(() => ({ fetchSessionPreview: vi.fn(), startSession: vi.fn(), stopSession: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), ...api }));
const shell = vi.hoisted(() => ({ features: [] as string[] }));
vi.mock("../machine-jobs/MemberJobsShell", () => ({ MemberJobsShell: ({ children }: { children: (context: object) => ReactNode }) => <>{children({
  slug: "lab", makerspaceId: 1, ready: true, bootstrapError: false, features: shell.features, path: (part = "") => `/m/lab/${part}` })}</> }));

const rate = { unit_amount: "120.00", currency: "inr", increment: 15, minimum: 30, discount_name: "" };
const live: MemberSession = { id: 5, makerspace_id: 1, machine_id: 3, machine_name: "Laser A", machine_type_name: "Laser cutter",
  source: "member_qr", status: "live", started_at: "2026-11-02T09:00:00Z", ended_at: null, minutes: 0, stop_reason: "", flagged: false,
  charge_state: "running", rate, amount: "60.00", payment: null };
function preview(overrides: Partial<SessionPreview> = {}): SessionPreview {
  return { machine_id: 3, machine_name: "Laser A", machine_type_name: "Laser cutter", machine_status: "idle", billing: true, rate,
    digest: "abc", max_minutes: 240, closes_at: null, can_start: true, refusal: null, live_session: null, ...overrides };
}

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/machines/3/use"]}><Routes>
      <Route path="/m/:slug/machines/:machineId/use" element={<UseMachinePage />} />
    </Routes></MemoryRouter></QueryClientProvider>);
}

describe("Use this machine", () => {
  beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); shell.features = []; wokuOn(); });
  afterEach(() => { vi.useRealTimers(); wokuOff(); });

  it("offers Lead a supervised session only to a qualifier, and Report this machine broken to any member (F12/F14)", async () => {
    shell.features = ["machines.supervised_sessions", "machines.issue_reporting"];
    api.fetchSessionPreview.mockResolvedValue(preview({ may_instruct: false }));
    const first = show();
    expect(await screen.findByRole("button", { name: "Report this machine broken" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Lead a supervised session" })).toBeNull();
    first.unmount();
    api.fetchSessionPreview.mockResolvedValue(preview({ may_instruct: true }));
    show();
    expect(await screen.findByRole("link", { name: "Lead a supervised session" })).toHaveAttribute("href", "/m/lab/machines/3/supervise");
  });

  it("shows the frozen rate and rules, then starts with the digest it showed", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview());
    api.startSession.mockResolvedValue(live);
    const { container } = show();
    expect(await screen.findByText(/₹120.00 an hour · billed per 15 min · 30 min minimum|INR 120.00 an hour/)).toBeVisible();
    expect(screen.getByText("4 h")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Start session" }));
    await waitFor(() => expect(api.startSession).toHaveBeenCalledWith(3, "abc"));
    await expectNoA11yViolations(container);
  });

  it("offline, Start fails at once and no session opens when the connection returns (screens-02b-r6 F1)", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview());
    api.startSession.mockRejectedValue(new NetworkError());
    show();
    const start = await screen.findByRole("button", { name: "Start session" });
    try {
      onlineManager.setOnline(false);
      fireEvent.click(start);
      expect(await screen.findByRole("alert")).toBeVisible();
      expect(start).toBeEnabled();
      await act(async () => { onlineManager.setOnline(true); });
      expect(api.startSession).toHaveBeenCalledTimes(1);
    } finally { onlineManager.setOnline(true); }
  });

  it("explains a refusal in words and keeps Start disabled", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false, billing: false, rate: null,
      refusal: { code: "no_machine_access", detail: "x" } }));
    show();
    expect(await screen.findByText(/You have not been given access to this machine yet\. Ask the machine's manager/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Start session" })).toBeDisabled();
    expect(wokus()).toEqual(["no-access"]);
  });

  it.each([["machine_access_expired", ["no-access"]], ["membership_required", ["no-access"]], ["machine_booked", []], ["presence_required", []]] as const)(
    "a %s refusal shows Woku %j", async (code, poses) => {
      api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false, billing: false, rate: null, refusal: { code, detail: "x" } }));
      show();
      await screen.findByRole("button", { name: "Start session" });
      expect(wokus()).toEqual(poses);
    });

  it("keeps Woku off a card that shows a price", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false, refusal: { code: "no_machine_access", detail: "x" } }));
    show();
    await screen.findByRole("button", { name: "Start session" });
    expect(wokus()).toEqual([]);
  });

  it("a required test comes with a link to it (persona-fx-workshop F2)", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false,
      refusal: { code: "machine_quiz_required", detail: "x", quiz_id: 12, quiz_title: "Laser safety" } }));
    show();
    expect(await screen.findByText("Pass this test before using this machine: Laser safety")).toBeVisible();
    expect(screen.getByRole("link", { name: "Take the test" })).toHaveAttribute("href", "/m/lab/member?test=12#tests");
  });

  it("offers no test to a person who cannot take it now: tests off, or a guest (persona-fx-workshop-r2 F2)", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false,
      refusal: { code: "machine_quiz_required", detail: "x", quiz_id: null, quiz_title: null } }));
    show();
    expect(await screen.findByText("This machine needs a test that cannot be taken right now. Ask the machine's manager.")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Take the test" })).toBeNull();
  });

  it("shows the live session with Stop instead of Start", async () => {
    api.fetchSessionPreview.mockResolvedValue(preview({ can_start: false, refusal: { code: "session_already_live", detail: "" }, live_session: live }));
    api.stopSession.mockResolvedValue({ ...live, status: "closed", minutes: 20, charge_state: "raised" });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Stop session" }));
    await waitFor(() => expect(api.stopSession).toHaveBeenCalledWith(5));
    expect(screen.queryByRole("button", { name: "Start session" })).toBeNull();
  });
});

describe("a refused stop or start (screens-09 F15)", () => {
  beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); shell.features = []; });
  it("reads the machine again when the session had already closed, and keeps the reason on screen", async () => {
    api.fetchSessionPreview.mockResolvedValueOnce(preview({ can_start: false, live_session: live })).mockResolvedValue(preview());
    api.stopSession.mockRejectedValue(new StructuredApiError(409, { detail: "This session has closed.", code: "session_closed" }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Stop session" }));
    expect(await screen.findByRole("button", { name: "Start session" })).toBeEnabled();
    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Stop session" })).toBeNull();
  });
  it("reads the machine again when someone else started first", async () => {
    api.fetchSessionPreview.mockResolvedValueOnce(preview()).mockResolvedValue(preview({ can_start: false, refusal: { code: "machine_in_use", detail: "" } }));
    api.startSession.mockRejectedValue(new StructuredApiError(409, { detail: "In use.", code: "machine_in_use" }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Start session" }));
    await waitFor(() => expect(api.fetchSessionPreview).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Start session" })).toBeDisabled());
  });
});

describe("SessionTimerCard", () => {
  it("ticks once a second and keeps the clock out of the accessibility tree", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-02T09:01:05Z"));
    const onStop = vi.fn();
    render(<SessionTimerCard session={live} maxMinutes={240} onStop={onStop} stopping={false} />);
    expect(screen.getByText("0:01:05")).toHaveAttribute("aria-hidden", "true");
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getByText("0:01:07")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Stop session" }));
    expect(onStop).toHaveBeenCalled();
  });
});
