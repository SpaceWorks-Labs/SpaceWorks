/** screens-02b-r4 F4, F5, F6, F8 and F9: a stop never waits for a start, and what may still run is said by name. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastHost } from "../../../../../components/ui/ToastHost";
import { clearToasts, toastStore } from "../../../../../components/ui/toastStore";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { sendStopsBeforeSignOut } from "../../../../../lib/stopsBeforeSignOut";
import { AdapterControls } from "./AdapterControls";
import type { Binding } from "./adaptersApi";
import { ShelfCalibrate } from "./ShelfCalibrate";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";
import { usePointerLight } from "./usePointerLight";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate", "locate.calibrate"], enabled: true, status: null, ...over });
const machine = (id: string) => binding({ id, target_type: "machine", machine_id: 3, capabilities: ["control", "door.access"] });
const down = () => new StructuredApiError(503, { detail: "Try later." });
const locations = ["Shelf B2", "Shelf C1"];
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => ({ path: String(path), ...JSON.parse(String(init.body)) }));
const done = { status: "succeeded", result_code: "" };
/** Answers each POST; everything else is the ordinary screen data. */
let answer: (path: string, body: Record<string, unknown>) => unknown;
let client: QueryClient;
const view = (ui: ReactNode) => <QueryClientProvider client={client}>{ui}<ToastHost /></QueryClientProvider>;
const deferred = () => { let resolve!: () => void; const promise = new Promise<object>(done => { resolve = () => done({}); }); return { promise, resolve }; };
const press = async (name: string) => { fireEvent.click(await screen.findByRole("button", { name })); await act(async () => undefined); };
const confirm = async (name: string, group: string) => {
  fireEvent.click(within(screen.getByRole("group", { name: `Controls for ${group}` })).getByRole("button", { name }));
  if (name !== "Pause") fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name }));
  await act(async () => undefined);
};
const controls = (id: string, name: string) => <AdapterControls key={id} makerspaceId={1} adapterId="a1" binding={machine(id)} name={name} disabled={false} />;

beforeEach(() => {
  clearToasts(); answer = () => done;
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    const path = String(raw);
    if (init?.method === "POST") return answer(path, JSON.parse(String(init.body)) as Record<string, unknown>);
    if (path.includes("/position")) return { pose: null };
    if (path.includes("/poses")) return locations.map((id, index) => ({ id: `p${index}`, binding: "b2", target_type: "storage_location", target_id: id, pose: {}, note: "", saved_by: 1, updated_at: "2026-12-10T09:00:00Z" }));
    return { count: 2, next: null, previous: null, results: locations.map((id, index) => ({ id: index + 1, name: `Item ${index}`, storage_location: id })) };
  });
});
afterEach(() => { vi.useRealTimers(); clearToasts(); });

describe("F4: a stop and the starts still on their way", () => {
  const walk = async () => {
    render(view(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />));
    await screen.findByRole("button", { name: "Walk the shelves" });
    await waitFor(() => expect(client.isFetching()).toBe(0));
    await press("Walk the shelves");
  };

  it("two lights that answer in the wrong order are both followed by a stop", async () => {
    const lights = [deferred(), deferred()]; let next = 0;
    answer = (_path, body) => body.mode === "clear" ? done : lights[next++].promise;
    await walk();
    await press("Next location");
    await press("Stop");
    expect(posts().map(row => row.mode)).toEqual(["point", "point", "clear"]);
    await act(async () => { lights[1].resolve(); });
    expect(posts()).toHaveLength(3);
    await act(async () => { lights[0].resolve(); });
    await waitFor(() => expect(posts().map(row => row.mode)).toEqual(["point", "point", "clear", "clear"]));
    expect(await screen.findByRole("button", { name: "Walk the shelves" })).toBeVisible();
  });

  it("a stop that fails is said at once, although the light never answers", async () => {
    answer = (_path, body) => { if (body.mode === "clear") throw down(); return new Promise(() => undefined); };
    await walk();
    await press("Stop");
    expect(await screen.findByText("The stop did not get through. The pointer may still be on.")).toBeVisible();
  });

  it("Pause is pressed and sent while Resume gets no answer, and once more when it does", async () => {
    const resume = deferred();
    answer = (_path, body) => body.command === "resume" ? resume.promise : {};
    render(view(controls("m1", "Laser")));
    await confirm("Resume", "Laser");
    await confirm("Pause", "Laser");
    expect(posts().map(row => row.command)).toEqual(["resume", "pause"]);
    await act(async () => { resume.resolve(); });
    await waitFor(() => expect(posts().map(row => row.command)).toEqual(["resume", "pause", "pause"]));
  });
});

describe("F5: calibration can be stopped", () => {
  it.each([["a pointer", ["locate.indicate", "locate.calibrate"]], ["a pointer that can only be calibrated", ["locate.calibrate"]]])("%s: Stop pointing sends the stop, a failure says so", async (_name, capabilities) => {
    let works = false;
    answer = (_path, body) => { if (body.mode === "clear" && !works) throw down(); return done; };
    render(view(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={binding({ capabilities })} />));
    await press("Jog left");
    await press("Stop pointing");
    expect(await screen.findByText("The stop did not get through. The pointer may still be on.")).toBeVisible();
    expect(screen.getByText(/Press Stop pointing again\./)).toBeVisible();
    works = true;
    await press("Stop pointing");
    expect(await screen.findByText("Stopped.")).toBeVisible();
    expect(posts().filter(row => row.path === "/admin/adapter-bindings/b2/indicate").map(row => row.mode)).toEqual(["clear", "clear"]);
  });
});

function Lamp({ seconds, wait }: { seconds: number; wait?: number }) {
  const light = usePointerLight("b9", "Wall");
  return <button type="button" onClick={() => { void light.turnOn(async () => undefined, off, seconds, wait); }}>Light</button>;
}
const off = vi.fn(async (): Promise<unknown> => undefined);

describe("F6 and F9: signing out and leaving late", () => {
  beforeEach(() => { off.mockReset(); off.mockResolvedValue(undefined); });

  it("signing out sends the stop once, and waits a few seconds at most", async () => {
    vi.useFakeTimers();
    render(view(<Lamp seconds={30} />));
    await act(async () => { fireEvent.click(screen.getByText("Light")); });
    off.mockReturnValue(new Promise(() => undefined));
    const done = vi.fn();
    void sendStopsBeforeSignOut().then(done);
    expect(off).toHaveBeenCalledTimes(1);
    await act(async () => { await vi.advanceTimersByTimeAsync(2_900); });
    expect(done).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(200); });
    expect(done).toHaveBeenCalled();
  });

  it("nothing lit: signing out waits for nothing", async () => {
    render(view(<Lamp seconds={30} />));
    await sendStopsBeforeSignOut();
    expect(off).not.toHaveBeenCalled();
  });

  it("after the session ended the warning has its text, without a button that cannot work", async () => {
    const shown = render(view(<Lamp seconds={30} />));
    await press("Light");
    off.mockRejectedValue(new StructuredApiError(401, { detail: "Sign in again." }));
    shown.rerender(view(<p>Signed out</p>));
    expect((await screen.findAllByText(/The stop for Wall did not get through/))[0]).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop again" })).toBeNull();
  });

  it("the single pointer is stopped after 200 seconds too: its command waits ten minutes for the bridge", async () => {
    const shown = render(view(<ShelfIndicate makerspaceId={1} adapterId="a1" binding={binding()} />));
    const target = await screen.findByLabelText("Storage location");
    await waitFor(() => expect(target).toHaveTextContent("Shelf B2"));
    fireEvent.change(target, { target: { value: "Shelf B2" } });
    await press("Indicate");
    vi.useFakeTimers({ now: Date.now() + 200_000 });
    shown.rerender(view(<p>Another page</p>));
    expect(posts().map(row => row.mode)).toEqual(["point", "clear"]);
  });
});

describe("F8: which stop failed", () => {
  it("two machines give two warnings by name, and each sends its own stop again", async () => {
    answer = () => { throw down(); };
    const shown = render(view(<>{controls("m1", "Laser")}{controls("m2", "Lathe")}</>));
    await confirm("Power off", "Laser");
    await confirm("Pause", "Lathe");
    shown.rerender(view(<p>Another page</p>));
    await waitFor(() => expect(toastStore.snapshot().map(row => row.message.split(",")[0])).toEqual(["The stop for Laser did not get through", "The stop for Lathe did not get through"]));
    answer = () => ({});
    const before = posts().length;
    act(() => { toastStore.snapshot()[1].action!.onClick(); });
    await waitFor(() => expect(posts()).toHaveLength(before + 1));
    expect(posts().at(-1)).toMatchObject({ path: "/admin/adapter-bindings/m2/commands", command: "pause" });
    expect(toastStore.snapshot().map(row => row.message)).toContain("Stop sent to Lathe.");
  });

  it("a door that opened does not hide a power off that failed", async () => {
    answer = (_path, body) => { if (body.command === "power") throw down(); return {}; };
    const shown = render(view(controls("m1", "Laser")));
    await confirm("Power off", "Laser");
    await confirm("Unlock door", "Laser");
    await screen.findByText("Unlock door sent to Laser.");
    expect(screen.getByText("The stop did not get through. The machine may still be on.")).toBeVisible();
    shown.rerender(view(<p>Another page</p>));
    expect((await screen.findAllByText(/The stop for Laser did not get through/))[0]).toBeInTheDocument();
  });
});
