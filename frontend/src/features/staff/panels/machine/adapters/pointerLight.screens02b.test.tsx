import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastHost } from "../../../../../components/ui/ToastHost";
import { clearToasts, toastStore } from "../../../../../components/ui/toastStore";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { ShowOnShelf } from "../../../shelf/ShowOnShelf";
import { StocktakeShelfGuide } from "../../../shelf/StocktakeShelfGuide";
import { AdapterControls } from "./AdapterControls";
import type { Binding } from "./adaptersApi";
import { ShelfCalibrate } from "./ShelfCalibrate";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate", "locate.aim"], enabled: true, status: null, ...over });
const pose = { id: "p1", binding: "b2", target_type: "storage_location", target_id: "Shelf B2", pose: {}, note: "", saved_by: 1, updated_at: "2026-12-10T09:00:00Z" };
const stock = { count: 1, next: null, previous: null, results: [{ id: 1, name: "Drill", storage_location: "Shelf B2" }] };
const POINTER = /The stop (for .+ )?did not get through, so the pointer may still be on\./;
const mode = (init?: RequestInit) => JSON.parse(String(init?.body ?? "{}")).mode;
const isStop = (path: string, init?: RequestInit) => init?.method === "POST" && (path.endsWith("/clear") || mode(init) === "clear" || path.endsWith("/commands"));
const stops = () => staffRequest.mock.calls.filter(([path, init]) => isStop(String(path), init));
let client: QueryClient;
let stopWorks = true;
/** When set, a light request waits for it. */
let held: Promise<unknown> | null = null;
const screenOf = (ui: ReactNode) => <StrictMode><QueryClientProvider client={client}>{ui}</QueryClientProvider><ToastHost /></StrictMode>;

beforeEach(() => {
  clearToasts(); stopWorks = true; held = null;
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    const path = String(raw);
    if (isStop(path, init)) { if (!stopWorks) throw new StructuredApiError(503, { detail: "Try later." }); return { status: "succeeded", result_code: "" }; }
    if (init?.method === "POST") { if (held) await held; return {}; }
    if (path.includes("/position")) return { pose: null };
    if (path.includes("/poses")) return [pose];
    if (path.includes("/shelf-pointer/locations")) return [{ location: "Shelf B2", item_count: 1, covered: true }];
    return stock;
  });
});
afterEach(() => { clearToasts(); });

const click = async (name: string) => { const button = await screen.findByRole("button", { name }); await waitFor(() => expect(button).toBeEnabled()); fireEvent.click(button); };
const walk = async () => {
  const view = render(screenOf(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />));
  await screen.findByRole("button", { name: "Walk the shelves" });
  await waitFor(() => expect(client.isFetching()).toBe(0));
  await click("Walk the shelves");
  return view;
};
const places: [string, ReactNode, () => Promise<unknown>][] = [
  ["the single pointer", <ShelfIndicate key="i" makerspaceId={1} adapterId="a1" binding={binding()} />, async () => {
    const target = await screen.findByLabelText("Storage location");
    await waitFor(() => expect(target).toHaveTextContent("Shelf B2"));
    fireEvent.change(target, { target: { value: "Shelf B2" } });
    await click("Indicate"); await screen.findByText("Sent to the pointer.");
  }],
  ["the calibration", <ShelfCalibrate key="c" makerspaceId={1} adapterId="a1" binding={binding()} />, async () => {
    const jog = (await screen.findAllByRole("button")).find(button => /left/i.test(button.getAttribute("aria-label") ?? button.textContent ?? ""))!;
    fireEvent.click(jog); await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).endsWith("/jog"))).toBe(true));
  }],
  ["Show on shelf", <ShowOnShelf key="s" makerspaceId={1} targetType="item" targetId={5} covered />, async () => { await click("Show on shelf"); await screen.findByText("Pointer sent."); }],
  ["the stocktake guide", <StocktakeShelfGuide key="g" makerspaceId={1} products={[{ id: 1, name: "Drill", storage_location: "Shelf B2" }]} counted={new Set()} />, async () => {
    await click("Guide with the pointer"); await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).endsWith("/show"))).toBe(true));
  }],
];

describe("leaving a screen while the pointer is on (screens-02b L3)", () => {
  it("the walk sends the stop, and says nothing when it works", async () => {
    const view = await walk();
    await screen.findByText("Sent");
    view.rerender(screenOf(<p>Another page</p>));
    await waitFor(() => expect(stops()).toHaveLength(1));
    await act(async () => undefined);
    expect(toastStore.snapshot()).toEqual([]);
  });

  it.each(places)("%s sends the stop, and a stop that fails stays on the next screen until it works", async (_name, ui, start) => {
    const view = render(screenOf(ui));
    await start();
    stopWorks = false;
    view.rerender(screenOf(<p>Another page</p>));
    expect((await screen.findAllByText(POINTER))[0]).toBeInTheDocument();
    expect(stops()).toHaveLength(1);
    stopWorks = true;
    await click("Stop again");
    await waitFor(() => expect(toastStore.snapshot().map(row => row.message)).toEqual(["Stop sent."]));
    expect(stops()).toHaveLength(2);
  });

  it("closing the browser sends the stop in a request that outlives the page", async () => {
    await walk();
    await screen.findByText("Sent");
    act(() => { window.dispatchEvent(new Event("pagehide")); });
    expect(stops()).toHaveLength(1);
    expect(stops()[0][1]).toMatchObject({ keepalive: true });
  });

  it("a pointer that was never switched on, or is already off, sends nothing", async () => {
    const view = await walk();
    await screen.findByText("Sent");
    await click("Stop");
    await screen.findByRole("button", { name: "Walk the shelves" });
    view.rerender(screenOf(<p>Another page</p>));
    await act(async () => undefined);
    expect(stops()).toHaveLength(1);
  });

  it("another item in the same place counts as leaving", async () => {
    const at = (id: number) => screenOf(<ShowOnShelf makerspaceId={1} targetType="item" targetId={id} covered />);
    const view = render(at(5));
    await click("Show on shelf"); await screen.findByText("Pointer sent.");
    view.rerender(at(6));
    await waitFor(() => expect(stops()).toHaveLength(1));
    expect(JSON.parse(String(stops()[0][1]?.body))).toMatchObject({ target_id: "5" });
  });

  it("the stocktake guide stays, with its Stop, when the stop fails", async () => {
    render(screenOf(places[3][1])); await places[3][2]();
    stopWorks = false;
    await click("Stop guiding");
    expect(await screen.findByText(/Press Stop guiding again\./)).toBeVisible();
    expect(screen.getByText("The stop did not get through. The pointer may still be on.")).toBeVisible();
    stopWorks = true;
    await click("Stop guiding");
    expect(await screen.findByRole("button", { name: "Guide with the pointer" })).toBeVisible();
  });

  it("a machine is not stopped by leaving, but its failed stop is still said", async () => {
    const controls = (capabilities: string[]) => screenOf(<AdapterControls makerspaceId={1} adapterId="a1" binding={binding({ target_type: "machine", machine_id: 3, capabilities })} name="Laser" disabled={false} />);
    stopWorks = false;
    const view = render(controls(["control"]));
    await click("Pause");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Pause" }));
    await screen.findByText("The stop did not get through. The machine may still be on.");
    const before = stops().length;
    view.rerender(screenOf(<p>Another page</p>));
    expect((await screen.findAllByText(/The stop for Laser did not get through, so the machine may still be on\./))[0]).toBeInTheDocument();
    expect(stops()).toHaveLength(before);
  });
});

describe("a Stop pressed while the light is still being sent (screens-02b-r3 F4)", () => {
  it("wins: the stop is sent again after the light, and only then does the walk end", async () => {
    let arrive!: () => void;
    held = new Promise<void>(resolve => { arrive = resolve; });
    await walk();
    await screen.findByText("Sending…");
    await click("Stop");
    await screen.findByText("Stopping…");
    await waitFor(() => expect(stops()).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Stop" })).toBeVisible();
    await act(async () => { arrive(); });
    expect(await screen.findByRole("button", { name: "Walk the shelves" })).toBeVisible();
    expect(stops()).toHaveLength(2);
  });

  it("leaving in that moment also sends the stop after the light", async () => {
    let arrive!: () => void;
    held = new Promise<void>(resolve => { arrive = resolve; });
    const view = await walk();
    await screen.findByText("Sending…");
    view.rerender(screenOf(<p>Another page</p>));
    const before = stops().length;
    await act(async () => { arrive(); });
    await waitFor(() => expect(stops()).toHaveLength(before + 1));
  });
});
