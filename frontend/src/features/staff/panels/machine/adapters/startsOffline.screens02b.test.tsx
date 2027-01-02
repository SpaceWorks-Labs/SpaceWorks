/** screens-02b-r6 F1 and F2: a start never waits for the connection, and a stop also ends the jobs that are still on their way. */
import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NetworkError } from "../../../../../lib/api/errors";
import { useTagOutRelease, useTagOutStart } from "../../../../safety/api";
import { useJobMutation } from "../integrations/printerApi";
import { AdapterControls } from "./AdapterControls";
import { AdapterJobs } from "./AdapterJobs";
import type { Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../machinesApi", async original => ({ ...(await original<object>()), getMachines: async () => ({ results: [{ id: 3, name: "Laser", machine_type: { id: 9 } }] }) }));

const binding = (id = "b1", machine_id: number | null = 3): Binding => ({ id, target_type: "machine", machine_id, target_id: "", external_ref: "", capabilities: ["control", "job.dispatch"], enabled: true, status: null });
const done = { id: "c1", status: "succeeded", result_code: "" };
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => ({ path: String(path), ...JSON.parse(String(init.body)) }));
const sent = () => posts().map(row => row.command ?? "job");
let answer: (path: string) => unknown;
let client: QueryClient;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
const deferred = () => { let resolve!: () => void; const promise = new Promise<object>(ok => { resolve = () => ok({ id: "j1" }); }); return { promise, resolve }; };
const machine = (row = binding()) => <><AdapterControls makerspaceId={1} adapterId="a1" binding={row} name="Laser" disabled={false} />
  <AdapterJobs makerspaceId={1} adapterId="a1" binding={row} name="Laser" disabled={false} /></>;
const sendJob = async () => {
  const list = screen.getByLabelText("Running job");
  await within(list).findByText("Engraving");
  fireEvent.change(list, { target: { value: "42" } });
  fireEvent.click(screen.getByText("Send to adapter"));
  await act(async () => undefined);
};
const pause = async () => { fireEvent.click(screen.getByRole("button", { name: "Pause" })); await act(async () => undefined); };

beforeEach(() => {
  answer = () => done;
  client = new QueryClient({ defaultOptions: { queries: { retry: false, networkMode: "always" } } });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    const path = String(raw);
    if (init?.method === "POST") return answer(path);
    if (path.includes("/machine-service/board")) return { lanes: [{ machine_id: 3, running: [{ id: 42, title: "Engraving" }], assigned: [] }] };
    return { count: 0, next: null, previous: null, results: [] };
  });
});
afterEach(() => { onlineManager.setOnline(true); });

describe("F1: offline", () => {
  const offline = () => { onlineManager.setOnline(false); answer = () => { throw new NetworkError(); }; };
  const online = async () => { answer = () => done; const before = posts().length; await act(async () => { onlineManager.setOnline(true); await client.resumePausedMutations(); }); return posts().length - before; };

  it("a job for the adapter fails at once and is not sent when the connection returns", async () => {
    const shown = render(machine(), { wrapper });
    offline();
    await sendJob();
    expect(await screen.findByText("We couldn't reach the server. Check your connection, then try again.")).toBeInTheDocument();
    expect(screen.queryByText("Sending…")).toBeNull();
    shown.unmount();
    expect(await online()).toBe(0);
  });

  it("nor is a job for the printer", async () => {
    const { result } = renderHook(() => useJobMutation(1), { wrapper });
    offline();
    act(() => { result.current.mutate({ create: { binding_id: "p1", service_request_id: 42, external_job_id: "x" }, machineId: 3 }); });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(await online()).toBe(0);
  });

  it("nor is a release of a tagged out machine; a tag-out still arrives", async () => {
    const { result } = renderHook(() => ({ release: useTagOutRelease(1, 3), tag: useTagOutStart(1, 3) }), { wrapper });
    offline();
    act(() => { result.current.release.mutate({ note: "" }); result.current.tag.mutate({ reason: "Broken" }); });
    await waitFor(() => expect(result.current.release.isError).toBe(true));
    expect(await online()).toBe(1);
    expect(posts().at(-1)).toMatchObject({ path: "/admin/machines/3/tagout", reason: "Broken" });
  });
});

describe("F2: a job on its way when Pause is pressed", () => {
  it("to the adapter: Pause goes out at once, and once more behind the job", async () => {
    const job = deferred();
    answer = path => path.endsWith("/jobs") ? job.promise : done;
    render(machine(), { wrapper });
    await sendJob();
    await pause();
    expect(sent()).toEqual(["job", "pause"]);
    await act(async () => { job.resolve(); });
    await waitFor(() => expect(sent()).toEqual(["job", "pause", "pause"]));
  });

  it.each([[3, ["job", "pause", "pause"]], [4, ["job", "pause"]]])("to the printer of machine %s", async (id, expected) => {
    const job = deferred();
    answer = path => path.endsWith("/printer-jobs") ? job.promise : done;
    const { result } = renderHook(() => useJobMutation(1), { wrapper });
    render(machine(), { wrapper });
    act(() => { result.current.mutate({ create: { binding_id: "p1", service_request_id: 42, external_job_id: "x" }, machineId: id }); });
    await act(async () => undefined);
    await pause();
    await act(async () => { job.resolve(); });
    await waitFor(() => expect(sent()).toEqual(expected));
  });

  it("a job that somebody sends after the stop is not stopped by it", async () => {
    const resume = deferred();
    answer = path => path.endsWith("/commands") && sent().length === 1 ? resume.promise : done;
    render(machine(), { wrapper });
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Resume" }));
    await act(async () => undefined);
    await pause();
    await sendJob();
    await act(async () => { resume.resolve(); });
    expect(sent()).toEqual(["resume", "pause", "job"]);
  });
});
