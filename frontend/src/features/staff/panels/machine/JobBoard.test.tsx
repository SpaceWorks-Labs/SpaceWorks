import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MachineType } from "../../machinesApi";
import { persistSelectedMakerspace, readStoredMakerspace } from "../../staffTabs";
import { JobBoard } from "./JobBoard";
import { ownStatus } from "../../../../test/announcer";
// Decision 2178: the always-mounted announcer region repeats status text; these queries read the screen's own node.

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const type = { id: 7, slug: "laser", name: "Laser cutters", icon: "", is_builtin: false, managing_action: "manage_machines", makerspace: 1,
  capability_config: { metering_unit: "minutes", requires_booking: false } } as MachineType;
const base = { queue_id: 1, requester: { id: 50, username: "ana", display: "Ana" }, requester_name: "Ana", estimated_minutes: 30, eta: null, payment: null };
const job = (id: number, title: string, status: string, extra: object = {}) => ({ ...base, id, title, status, created_at: `2026-11-01T1${id}:00:00Z`, queued_at: `2026-11-01T1${id}:00:00Z`, ...extra });
const board = {
  machine_type_id: 7,
  lanes: [{ machine_id: 3, machine_name: "Laser A", status: "idle", locked_out: true, running: [], assigned: [] }],
  queue: [job(1, "Coasters", "accepted"), job(2, "Box lid", "accepted")],
  review: [job(3, "Sign", "pending")],
  waiting_on_member: [job(4, "Lamp", "changes_requested", { changes_code: "wrong_format" })],
  ready: [job(5, "Keyrings", "completed")],
  overdue_pickup_ids: [5], no_show_member_ids: [50],
};
const coded = (message: string, code: string) => Object.assign(new Error(message), { code, status: 409 });

function renderBoard(batchEnabled = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><JobBoard makerspaceId={1} machineType={type} batchEnabled={batchEnabled} pools={[]}
    machines={[{ id: 3, name: "Laser A", makerspace: 1, machine_type: type, status: "idle", is_active: true } as never]} /></QueryClientProvider>);
}

describe("JobBoard", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation(async (path: string) => path.includes("/board?") ? board : {});
  });

  it("keeps failed jobs that need a decision in view, with Reprint (persona-fx-machines F7)", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("/board?")
      ? { ...board, needs_decision: [job(6, "Bracket", "failed", { failure_outcome: "staff_decide" })] } : {});
    renderBoard();
    expect(await screen.findByRole("heading", { name: /Needs a decision/ })).toBeVisible();
    expect(screen.getByText("Bracket")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Reprint" }));
    // Decision 2193: the dialog says what the reprint will cost before it is created.
    expect(await screen.findByText(/This reprint is new work/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Reprint job" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/6/reprint", { method: "POST", body: "{}" }));
  });

  it("closes a decided failed job, so it leaves Needs a decision (persona-fx-machines r2 F2)", async () => {
    let closed = false;
    staffRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("/close-failed")) { closed = true; return job(6, "Bracket", "failed", { failure_outcome: "closed" }); }
      return path.includes("/board?")
        ? { ...board, needs_decision: closed ? [] : [job(6, "Bracket", "failed", { failure_outcome: "staff_decide" })] } : {};
    });
    renderBoard();
    fireEvent.click(await screen.findByRole("button", { name: "Close Bracket without a re-run" }));
    // It cannot be undone, so it is asked first (screens-02b S1).
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/machine-service/requests/6/close-failed", expect.anything());
    fireEvent.click(await screen.findByRole("button", { name: "Close without a re-run" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/6/close-failed", { method: "POST", body: "{}" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: /Needs a decision/ })).not.toBeInTheDocument());
    expect(screen.queryByText("Bracket")).not.toBeInTheDocument();
  });

  it("shows a refused action on its own card and never inside another confirmation (screens-02b F10)", async () => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw coded("The queue changed. Load it again.", "stale");
      return path.includes("/board?") ? board : {};
    });
    renderBoard();
    fireEvent.click(await screen.findByRole("button", { name: "Move Coasters down" }));
    const card = (await screen.findByText("The queue changed. Load it again.")).closest("li");
    expect(within(card!).getByText("Coasters")).toBeVisible();
    fireEvent.click(within(screen.getByText("Keyrings").closest("li")!).getByRole("button", { name: "More actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Mark not collected" }));
    const dialog = await screen.findByRole("dialog", { name: "Mark not collected?" });
    expect(within(dialog).queryByText("The queue changed. Load it again.")).toBeNull();
  });

  it("lays out lanes, queue, review, waiting and ready with their flags", async () => {
    renderBoard();
    expect(await screen.findByRole("heading", { name: "Laser A" })).toBeVisible();
    expect(screen.getByText("Locked out: maintenance overdue")).toBeVisible();
    expect(screen.getByRole("heading", { name: /To review/ })).toBeVisible();
    expect(screen.getByText("Needs changes")).toBeVisible();
    expect(screen.getByText("Wrong file format")).toBeVisible();
    expect(screen.getByText("Waiting over 14 days")).toBeVisible();
    expect(screen.getAllByText("Member has missed pickups before").length).toBeGreaterThan(0);
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-service/board?machine_type_id=7");
  });

  it("uses the board's space for an added event link even when local storage points elsewhere", async () => {
    const previous = readStoredMakerspace();
    persistSelectedMakerspace(99);
    try {
      staffRequest.mockImplementation(async (path: string) => path.includes("/board?")
        ? board : { event: null, options: [], locked: false });
      renderBoard();
      const card = (await screen.findByText("Coasters")).closest("li")!;
      fireEvent.click(within(card).getByRole("button", { name: "Event" }));
      await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
        "/admin/makerspace/1/machine-use/request/1/event",
      ));
      expect(staffRequest.mock.calls.some(([path]) => String(path).includes("/makerspace/99/"))).toBe(false);
    } finally { persistSelectedMakerspace(previous); }
  });

  it("reorders with accessible move buttons", async () => {
    renderBoard();
    fireEvent.click(await screen.findByRole("button", { name: "Move Box lid up" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/2/reorder", { method: "POST", body: JSON.stringify({ position: 1 }) }));
    expect(screen.getByRole("button", { name: "Move Coasters up" })).toBeDisabled();
  });

  it("turns Accept into Send quote when the type needs a quote", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("/board?")) return board;
      if (path.endsWith("/accept")) throw coded("Send a quote instead.", "quote_required");
      return {};
    });
    renderBoard();
    fireEvent.click(await screen.findByRole("button", { name: "Accept" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Accept job" }));
    expect(await screen.findByRole("heading", { name: /Send quote: Sign/ })).toBeVisible();
    expect(ownStatus()).toHaveTextContent(/needs a quote/);
    // Off until it is known what the job will use.
    await waitFor(() => expect(screen.getByRole("button", { name: "Send quote" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Send quote" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/3/quote", expect.objectContaining({ method: "POST" })));
  });

  it("explains a payment-due refusal at pickup", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("/board?")) return board;
      if (path.endsWith("/collect")) throw coded("Charge must be settled.", "payment_due");
      return {};
    });
    renderBoard();
    fireEvent.click(await screen.findByRole("button", { name: "Collect" }));
    fireEvent.change(screen.getByLabelText(/Pickup code/), { target: { value: "AB12" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark collected" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/must be paid before pickup/);
    expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/5/collect", { method: "POST", body: JSON.stringify({ pickup_code: "AB12", collector_name: "" }) });
  });

  it("starts a batch from two selected queued jobs", async () => {
    renderBoard(true);
    fireEvent.click(await screen.findByRole("checkbox", { name: "Select Coasters for a batch" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select Box lid for a batch" }));
    fireEvent.click(screen.getByRole("button", { name: "Start as batch" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getAllByText(/50% of the run/)).toHaveLength(2);
    fireEvent.change(within(dialog).getByLabelText("Machine"), { target: { value: "3" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Start batch" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-service/batches", expect.objectContaining({ method: "POST" })));
    const body = JSON.parse(staffRequest.mock.calls.find(([path]) => String(path).endsWith("/batches"))![1].body);
    expect(body).toMatchObject({ job_ids: [1, 2], machine_id: 3, plans: { 1: { estimated_minutes: 30 }, 2: { estimated_minutes: 30 } } });
  });
});
