/** screens-02b-r5 F3 and F4: the screen says "stopped" only when the bridge has confirmed it. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearToasts, toastStore } from "../../../../../components/ui/toastStore";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { ShowOnShelf } from "../../../shelf/ShowOnShelf";
import { AdapterControls } from "./AdapterControls";
import { AdapterJobs } from "./AdapterJobs";
import type { Binding } from "./adaptersApi";
import { ShelfCalibrate } from "./ShelfCalibrate";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const now = "2026-12-10T09:00:00Z";
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate", "locate.calibrate"], enabled: true, status: null, ...over });
type Row = { id: string; status: string; result_code: string };
/** What the bridge has done with the commands so far, by id: "k1" is the first one sent. */
let rows: Row[];
let listFails: unknown;
let job: Record<string, unknown>;
const row = (id: string) => rows.find(item => item.id === id)!;
const wait = async (seconds: number) => { await act(async () => { await vi.advanceTimersByTimeAsync(seconds * 1000); }); };
const press = async (name: string) => { fireEvent.click(screen.getByRole("button", { name })); await wait(0); };
const confirm = async (name: string) => { await press(name); fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name })); await wait(0); };
const view = (ui: ReactNode, client: QueryClient) => <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
const show = async (ui: ReactNode) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 600_000 } } });
  const shown = render(view(ui, client));
  await wait(1);
  return { leave: async () => { shown.rerender(view(<p>Another page</p>, client)); await wait(0); } };
};
const WARNING = "The stop did not get through. The pointer may still be on.";
const TOAST = /The stop for .+ did not get through/;

beforeEach(() => {
  vi.useFakeTimers(); clearToasts(); rows = []; listFails = null;
  job = { id: "j2", service_request_id: 5, service_request_name: "Bracket", machine_name: "Prusa", state: "awaiting", telemetry_state: "", progress_percent: null, outcome: null, actual_minutes: null, percent_complete: null,
    failure_reason: "", reported_at: null, applied_at: null, created_at: now, command_status: "leased", command_attempts: 1, command_error: "" };
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    const path = String(raw);
    if (path.endsWith("/shelf-pointer/clear") || path.endsWith("/shelf-pointer/show")) return { sent: 1 };
    if (init?.method === "POST") { const sent = { id: `k${rows.length + 1}`, status: "queued", result_code: "" }; rows.push(sent); return { ...sent }; }
    if (path === "/admin/adapters/a1/commands") { if (listFails) throw listFails; return rows.map(item => ({ ...item })).reverse(); }
    if (path.includes("/position")) return { pose: null };
    if (path.includes("/poses")) return [{ id: "p1", binding: "b2", target_type: "storage_location", target_id: "Shelf B2", pose: { pan: 1 }, note: "", saved_by: 1, updated_at: now }];
    if (path.includes("/jobs")) return { count: 1, next: null, previous: null, results: [job] };
    return { count: 1, next: null, previous: null, results: [{ id: 1, name: "Drill", storage_location: "Shelf B2" }] };
  });
});
afterEach(() => { vi.useRealTimers(); clearToasts(); });

/** Each pointer screen, with its light on, and the name of its stop button. */
const pointers: [string, () => Promise<{ leave: () => Promise<void> }>, string][] = [
  ["the calibration", async () => { const shown = await show(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={binding()} />); await press("Jog left"); return shown; }, "Stop pointing"],
  ["the single pointer", async () => { const shown = await show(<ShelfIndicate makerspaceId={1} adapterId="a1" binding={binding()} />);
    fireEvent.change(screen.getByLabelText("Storage location"), { target: { value: "Shelf B2" } }); await press("Indicate"); expect(screen.getByText("Sent to the pointer.")).toBeVisible(); return shown; }, "Stop pointing"],
  ["the walk", async () => { const shown = await show(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />); await press("Walk the shelves"); expect(screen.getByText("Sent")).toBeVisible(); return shown; }, "Stop"],
];

describe("F3: a stop of a pointer", () => {
  it.each(pointers)("%s: sent first, stopped when the bridge confirms it", async (_name, start, stop) => {
    await start();
    await press(stop);
    expect(screen.getByText("Stop sent.")).toBeVisible();
    await wait(10);
    expect(screen.queryByText("Stopped.")).toBeNull();
    row("k2").status = "succeeded";
    await wait(3);
    expect(screen.getByText("Stopped.")).toBeVisible();
    await wait(60);
    expect(screen.queryByText(WARNING)).toBeNull();
  });

  it.each(pointers)("%s: a refusal and 30 seconds of silence give the warning, with the stop button still there", async (_name, start, stop) => {
    await start();
    await press(stop);
    Object.assign(row("k2"), { status: "failed", result_code: "command_unknown" });
    await wait(3);
    expect(screen.getByRole("alert")).toHaveTextContent(new RegExp(`${WARNING}.*The bridge answered that it could not do this \\(command_unknown\\)\\.`));
    await press(stop);
    expect(screen.queryByText(WARNING)).toBeNull();
    listFails = new StructuredApiError(503, { detail: "Try later." });
    await wait(31);
    expect(screen.getByRole("alert")).toHaveTextContent(/The bridge has not confirmed the stop\./);
    expect(screen.queryByText("Stopped.")).toBeNull();
  });

  it.each(pointers)("%s: left before the answer, the next screen still says that the stop never arrived", async (_name, start, stop) => {
    const shown = await start();
    await press(stop);
    await shown.leave();
    row("k2").status = "expired";
    await wait(3);
    expect(toastStore.snapshot().map(item => item.message)).toEqual([expect.stringMatching(TOAST)]);
    act(() => { toastStore.snapshot()[0].action!.onClick(); });
    await wait(0);
    expect(toastStore.snapshot().map(item => item.message)).toEqual(["Stop sent."]);
    await wait(31);
    expect(toastStore.snapshot().map(item => item.message)).toContainEqual(expect.stringMatching(TOAST));
  });

  it("the stop sent by leaving the screen is followed too, and a signed-out person hears nothing", async () => {
    const shown = await pointers[0][1]();
    await shown.leave();
    row("k2").status = "failed";
    await wait(3);
    expect(toastStore.snapshot()).toHaveLength(1);
    clearToasts();
    act(() => { toastStore.snapshot(); });
    const again = await pointers[0][1]();
    listFails = new StructuredApiError(401, { detail: "Sign in again." });
    await again.leave();
    await wait(60);
    expect(toastStore.snapshot()).toEqual([]);
  });

  it("a new light drops the question about the old stop", async () => {
    await pointers[2][1]();
    await press("Stop");
    await press("Stop"); // pressed twice: only the last one counts
    row("k2").status = "failed";
    row("k3").status = "succeeded";
    await wait(3);
    expect(screen.getByText("Stopped.")).toBeVisible();
    await press("Walk the shelves");
    expect(screen.queryByText("Stopped.")).toBeNull();
  });

  it("Show on shelf gets no rows, so it says only that the stop was sent", async () => {
    await show(<ShowOnShelf makerspaceId={1} targetType="item" targetId={5} covered />);
    await press("Show on shelf");
    await press("Clear");
    expect(screen.getByText("Stop sent.")).toBeVisible();
    await press("Show on shelf");
    expect(screen.queryByText("Stop sent.")).toBeNull();
  });
});

describe("F4: a bridge that does not know a move or the stop", () => {
  const calibrate = () => show(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={binding({ capabilities: ["locate.calibrate"] })} />);

  it("says why the pointer did not move, until the next move", async () => {
    await calibrate();
    await press("Jog left");
    Object.assign(row("k1"), { status: "failed", result_code: "unknown_field" });
    await wait(3);
    expect(screen.getByRole("alert")).toHaveTextContent("The bridge refused this move (unknown_field). It may need an update.");
    await press("Jog left");
    expect(screen.queryByRole("alert")).toBeNull();
    row("k2").status = "failed";
    await wait(3);
    expect(screen.getByRole("alert")).toHaveTextContent("The bridge refused this move. It may need an update.");
  });

  it("a move that a stop ended is no refusal, and a refused stop is the pointer warning", async () => {
    await calibrate();
    await press("Jog left");
    await press("Stop pointing");
    Object.assign(row("k1"), { status: "failed", result_code: "superseded" });
    Object.assign(row("k2"), { status: "failed", result_code: "command_unknown" });
    await wait(3);
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(screen.getByRole("alert")).toHaveTextContent(WARNING);
    expect(screen.queryByText("Stopped.")).toBeNull();
  });
});

describe("F3: a stop of a machine", () => {
  const controls = () => show(<AdapterControls makerspaceId={1} adapterId="a1" binding={binding({ target_type: "machine", machine_id: 3, capabilities: ["control"] })} name="Laser" disabled={false} />);

  it("Pause acts on the first press; cancelling and cutting the power ask, and the question never waits (decision 2352)", async () => {
    await controls();
    await press("Pause");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(rows).toHaveLength(1);
    expect(screen.getByText("Pause sent to Laser.")).toBeVisible();
    staffRequest.mockImplementation(() => new Promise(() => undefined)); // no answer to anything from here on
    for (const name of ["Cancel job", "Power off"]) {
      const before = staffRequest.mock.calls.length;
      await press(name);
      expect(staffRequest.mock.calls).toHaveLength(before);
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));
      await wait(0);
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(staffRequest.mock.calls).toHaveLength(before + 1);
    }
  });

  it("says who confirmed what", async () => {
    await controls();
    await confirm("Power off");
    expect(screen.getByText("Power off sent to Laser.")).toBeVisible();
    row("k1").status = "succeeded";
    await wait(3);
    expect(screen.getByText("Laser confirmed: Power off.")).toBeVisible();
  });

  it("warns when nothing is confirmed, until a start gets through, and after leaving", async () => {
    const shown = await controls();
    await confirm("Power off");
    await wait(31);
    expect(screen.getByRole("alert")).toHaveTextContent(/The machine may still be on\..*The bridge has not confirmed the stop\./);
    await shown.leave();
    expect(toastStore.snapshot().map(item => item.message)).toEqual([expect.stringMatching(/The stop for Laser did not get through/)]);
  });

  const jobs = async () => {
    await show(<AdapterJobs makerspaceId={1} adapterId="a1" name="Laser" binding={binding({ target_type: "machine", machine_id: 3 })} disabled={false} />);
    fireEvent.click(screen.getByText("Jobs"));
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
  };

  it("a job the bridge may have started counts as cancelled only when the bridge says so", async () => {
    await jobs();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel job" }));
    await wait(0);
    expect(screen.getByText("The adapter was told to cancel Bracket.")).toBeVisible();
    await wait(31);
    expect(screen.getByRole("alert")).toHaveTextContent("The machine may still be on.");
  });

  it("a job that no bridge ever fetched is cancelled at once", async () => {
    await jobs();
    Object.assign(job, { state: "cancelled", command_attempts: 0, command_error: "superseded" });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel job" }));
    await wait(1);
    expect(screen.getByText("Bracket is cancelled.")).toBeVisible();
    await wait(60);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
