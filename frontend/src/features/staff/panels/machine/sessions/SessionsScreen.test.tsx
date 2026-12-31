import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { expectNoA11yViolations } from "../../../../../test/axe";
import { staffSessionErrorMessage, type StaffSession } from "../../../../machine-sessions/api";
import { SessionList, SessionsScreen } from "./SessionsScreen";
import { SessionSettingsEditor } from "./SessionSettingsEditor";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const flagged: StaffSession = { id: 9, makerspace_id: 1, machine_id: 3, machine_name: "Laser A", machine_type_name: "Laser cutter",
  source: "member_qr", status: "review", started_at: "2026-11-01T09:00:00Z", ended_at: "2026-11-01T13:00:00Z", minutes: 240,
  stop_reason: "max_length", flagged: true, charge_state: "held", rate: { unit_amount: "120.00", currency: "inr", increment: 15, minimum: 30, discount_name: "" },
  amount: "480.00", payment: null, member_id: 4, member_name: "Asha", needs_review: true, service_request_id: null, duration_minutes: 240,
  amendments: [] };
const page = (rows: StaffSession[]) => ({ count: rows.length, next: null, previous: null, results: rows });

function show(url = "/staff/machines?view=sessions&session_status=review") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[url]}><SessionsScreen makerspaceId={1} machines={[]} onBack={vi.fn()} /></MemoryRouter>
  </QueryClientProvider>);
}

describe("staff machine sessions", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("lists sessions to check and corrects the time with a reason", async () => {
    staffRequest.mockImplementation(async (path?: string) => String(path).includes("/amend") ? { ...flagged, minutes: 50 } : page([flagged]));
    const { container } = show();
    expect(await screen.findByText(/Asha · Laser A/)).toBeVisible();
    expect(screen.getByText("Check the time")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Correct time" }));
    fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Left early" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-sessions/9/amend",
      { method: "POST", body: JSON.stringify({ minutes: 50, reason: "Left early" }) }));
    await expectNoA11yViolations(container);
  });

  it("speaks about the member, not to them, when a start for somebody else is refused (decision 2408)", () => {
    const refused = (code: string) => staffSessionErrorMessage(new StructuredApiError(403, { code, detail: "Server text." }));
    expect(refused("lending_rules")).toBe("This person doesn't meet the rules for this. Someone who manages members can check.");
    for (const code of ["member_restricted", "membership_required", "membership_paused", "waiver_acceptance_required", "presence_required",
      "no_machine_access", "machine_access_expired", "machine_quiz_required", "booking_required", "session_already_live"]) {
      expect(refused(code)).toMatch(/^This person/);
    }
    expect(refused("machine_in_use")).toBe("Someone is using this machine right now.");
    expect(refused("added_later")).toBe("Server text.");
  });

  it("confirms a session under review", async () => {
    staffRequest.mockImplementation(async (path?: string) => String(path).includes("/confirm") ? { ...flagged, needs_review: false } : page([flagged]));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-sessions/9/confirm", { method: "POST", body: undefined }));
  });

  it("offers Assign for an unattributed device session and Stop for a live one", async () => {
    staffRequest.mockResolvedValue(page([{ ...flagged, member_id: null, member_name: "", source: "device", stop_reason: "device" },
      { ...flagged, id: 10, status: "live", needs_review: false, ended_at: null, charge_state: "running" }]));
    show();
    expect(await screen.findByRole("button", { name: "Assign member" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
    expect(screen.getByRole("button", { name: "Stop session" })).toBeVisible();
    expect(screen.getByText("Unattributed")).toBeVisible();
  });

  it("offers Try again when the list fails, and never calls a failed list empty (screens-02b F19)", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Try later." }));
    show();
    expect((await screen.findAllByRole("alert"))[0]).toBeVisible();
    expect(screen.queryByText(/Nothing to check/)).toBeNull();
    staffRequest.mockResolvedValue(page([]));
    screen.getAllByRole("button", { name: /Try again|Retry/ }).forEach(button => fireEvent.click(button));
    expect(await screen.findByText(/Nothing to check/)).toBeVisible();
  });

  it("goes back a page when the last row of the last page is gone (screens-02b F18)", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("page=2")) throw new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" });
      return { count: 25, next: "next", previous: null, results: [flagged] };
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SessionList makerspaceId={1} status="review" /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("page=2"))).toBe(true));
    expect(await screen.findByText(/Asha · Laser A/)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("saves the per-type maximum length", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PUT"
      ? { session_max_minutes: 90 } : { session_max_minutes: 240 });
    render(<QueryClientProvider client={new QueryClient()}><SessionSettingsEditor makerspaceId={1} machineTypeId={2} /></QueryClientProvider>);
    const input = await screen.findByLabelText("Longest session (minutes)");
    expect(input).toHaveValue(240);
    fireEvent.change(input, { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-types/2/session-settings",
      { method: "PUT", body: JSON.stringify({ session_max_minutes: 90 }) }));
    expect(await screen.findByText("Session setting saved.")).toBeVisible();
  });
});

describe("stopping a live session (UX-B 1.0.0)", () => {
  it("asks before stopping someone's live session and sends one stop", async () => {
    staffRequest.mockReset();
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? {} :
      page([{ ...flagged, id: 10, status: "live", needs_review: false, ended_at: null, charge_state: "running" }]));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Stop session" }));
    const { within } = await import("@testing-library/react");
    const dialog = await screen.findByRole("dialog", { name: "Stop this session?" });
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Stop session" }));
    await waitFor(() => expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1));
  });
});
