/** Decision 2411: a start says which last stop its screen knew, and a refusal says in plain words what happened. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { PrinterJobsList } from "../integrations/PrinterJobsList";
import type { PrinterBinding } from "../integrations/printerApi";
import { adapterErrorMessage } from "./adapterCopy";
import { AdapterControls } from "./AdapterControls";
import { AdapterJobs } from "./AdapterJobs";
import type { Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../machinesApi", async original => ({ ...(await original<object>()), getMachines: async () => ({ results: [{ id: 3, name: "Laser", machine_type: { id: 9 } }] }) }));

const binding = (last_stop_id?: string | null): Binding => ({ id: "b1", target_type: "machine", machine_id: 3, target_id: "", external_ref: "", capabilities: ["control", "job.dispatch"], enabled: true, status: null, last_stop_id });
const printer = (last_stop_id: string | null) => ({ id: "p1", makerspace: 1, device: "d1", machine: 3, enabled: true, auto_apply_terminal: false, created_at: "", updated_at: "", last_stop_id }) as PrinterBinding;
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => ({ path: String(path), body: JSON.parse(String(init.body)) as Record<string, unknown> }));
const refusal = (body: Record<string, string> = {}) => new StructuredApiError(409, { detail: "The machine was stopped.", code: "machine_stopped", ...body });
const PLAIN = "This machine was stopped in the meantime. Look at the machine, then press the start button again if it is safe.";
let answer: () => unknown;
let client: QueryClient;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
const controls = (row: Binding) => <AdapterControls makerspaceId={1} adapterId="a1" binding={row} name="Laser" disabled={false} />;
const press = async (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
  if (name !== "Pause") fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name }));
  await act(async () => undefined);
};
const fill = async (label: string, value: string, option?: string) => {
  const field = screen.getByLabelText(label);
  if (option) await within(field).findByText(option);
  fireEvent.change(field, { target: { value } });
};

beforeEach(() => {
  answer = () => ({ id: "c1", status: "succeeded", result_code: "" });
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    if (init?.method === "POST") return answer();
    if (String(raw).includes("/machine-service/board")) return { lanes: [{ machine_id: 3, running: [{ id: 42, title: "Engraving" }], assigned: [] }] };
    return { count: 0, next: null, previous: null, results: [] };
  });
});

describe("controls", () => {
  it.each([["stop-1", "stop-1"], [null, null]])("a start sends the last stop the screen knew (%s)", async (known, sent) => {
    render(controls(binding(known)), { wrapper });
    await press("Resume");
    expect(posts()[0].body).toMatchObject({ command: "resume", after_stop: sent });
  });

  it("keeps what was known when the button was pressed, sends nothing with a stop, and nothing to an older server", async () => {
    const shown = render(controls(binding("stop-1")), { wrapper });
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    shown.rerender(controls(binding("stop-2")));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Resume" }));
    await act(async () => undefined);
    expect(posts()[0].body.after_stop).toBe("stop-1");
    await press("Pause");
    expect(posts()[1].body).not.toHaveProperty("after_stop");
    shown.rerender(controls(binding(undefined)));
    await press("Resume");
    expect(posts()[2].body).not.toHaveProperty("after_stop");
  });

  it("says that the machine was stopped, and reads the screens again", async () => {
    answer = () => { throw refusal(); };
    const read = vi.spyOn(client, "invalidateQueries");
    render(controls(binding(null)), { wrapper });
    await press("Resume");
    expect(await screen.findByRole("alert")).toHaveTextContent(PLAIN);
    expect(read).toHaveBeenCalledWith({ queryKey: ["device-adapters"] });
  });

  it("a stop of this tab is one it knows", async () => {
    client.setQueryData(["device-adapters", 1, "detail", "a1"], { bindings: [binding(null)] });
    client.setQueryData(["printer-bindings", 1], [printer(null)]);
    answer = () => ({ id: "stop-9", status: "succeeded", result_code: "" });
    render(controls(binding(null)), { wrapper });
    await press("Pause");
    await waitFor(() => expect(client.getQueryData<{ bindings: Binding[] }>(["device-adapters", 1, "detail", "a1"])?.bindings[0].last_stop_id).toBe("stop-9"));
    expect(client.getQueryData<PrinterBinding[]>(["printer-bindings", 1])?.[0].last_stop_id).toBe("stop-9");
  });
});

describe("a job for the adapter", () => {
  const send = async () => {
    await fill("Running job", "42", "Engraving");
    fireEvent.click(screen.getByText("Send to adapter"));
    await act(async () => undefined);
  };
  const jobs = <AdapterJobs makerspaceId={1} adapterId="a1" binding={binding("stop-1")} name="Laser" disabled={false} />;

  it("sends the last stop, and says who stopped the machine when the server names them", async () => {
    answer = () => { throw refusal({ stopped_by: "Bina" }); };
    render(jobs, { wrapper });
    await send();
    expect(posts()[0].body).toEqual({ service_request_id: 42, after_stop: "stop-1" });
    expect(await screen.findByRole("alert")).toHaveTextContent("Bina stopped this machine in the meantime.");
  });
});

describe("a job for the printer", () => {
  it("sends the last stop of the chosen printer and says why it was refused", async () => {
    answer = () => { throw refusal({ automatic: "true" }); };
    render(<PrinterJobsList makerspaceId={1} machineTypeId={9} bindings={[printer("stop-3")]} machines={[]} deviceName={() => "Printer agent"} />, { wrapper });
    await fill("Printer", "p1");
    await fill("Running job", "42", "Engraving");
    await fill("Printer job name", "part.gcode");
    fireEvent.click(screen.getByText("Send to printer"));
    expect(await screen.findByText(/switched off automatically in the meantime/)).toBeInTheDocument();
    expect(posts()[0].body).toMatchObject({ binding_id: "p1", after_stop: "stop-3" });
  });
});

it("never shows the server's words for this refusal", () => {
  expect(adapterErrorMessage(refusal())).toBe(PLAIN);
});
