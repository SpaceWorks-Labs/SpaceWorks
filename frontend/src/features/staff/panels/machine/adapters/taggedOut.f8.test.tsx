/** F8: a tagged-out machine offers no start anywhere; stops stay, and the reason is tied to the dead buttons. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../../../../components/ui/EmptyState";
import { announcerRegion, listenToAnnouncer } from "../../../../../test/announcer";
import { NetworkError, StructuredApiError } from "../../../../../lib/api/errors";
import { TagOutPanel } from "../../../../safety/TagOutPanel";
import { PrinterJobsList } from "../integrations/PrinterJobsList";
import type { PrinterBinding } from "../integrations/printerApi";
import { AdapterControls } from "./AdapterControls";
import { AdapterJobs } from "./AdapterJobs";
import type { Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../machinesApi", async original => ({ ...(await original<object>()), getMachines: async () => ({ results: [{ id: 3, name: "Laser", machine_type: { id: 9 } }] }) }));

const SINCE = "2027-01-01T09:00:00Z";
const WHY = "This machine is tagged out for safety and cannot be started.";
const WHO = "Somebody who manages the machine can release it with a sign-off note, on the machine's page.";
const binding = (tagged_out_since: string | null): Binding => ({ id: "b1", target_type: "machine", machine_id: 3, target_id: "", external_ref: "", capabilities: ["control", "job.dispatch"], enabled: true, status: null, last_stop_id: null, tagged_out_since });
let client: QueryClient;
let answer: (path: string) => unknown;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
const controls = (row: Binding) => <AdapterControls makerspaceId={1} adapterId="a1" binding={row} name="Laser" disabled={false} />;

beforeEach(() => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  answer = () => ({ id: "c1", status: "succeeded", result_code: "" });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (raw: string, init?: RequestInit) => {
    if (init?.method === "POST") return answer(String(raw));
    if (String(raw).includes("/tagout")) return { tagged_out: false, current: null, history: [], can_tag_out: true, can_release: false };
    if (String(raw).includes("/machine-service/board")) return { lanes: [{ machine_id: 3, running: [{ id: 42, title: "Engraving" }], assigned: [] }] };
    return { count: 0, next: null, previous: null, results: [] };
  });
});

describe("a tagged-out machine", () => {
  it("disables every start, keeps every stop, and says why to whoever reaches the button", () => {
    render(controls(binding(SINCE)), { wrapper });
    for (const name of ["Resume", "Power on"]) {
      const button = screen.getByRole("button", { name });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription(`${WHY} ${WHO}`);
    }
    for (const name of ["Pause", "Cancel job", "Power off"]) expect(screen.getByRole("button", { name })).toBeEnabled();
  });

  it("offers the starts again once released, and sends nothing by itself", () => {
    const shown = render(controls(binding(SINCE)), { wrapper });
    shown.rerender(controls(binding(null)));
    expect(screen.getByRole("button", { name: "Resume" })).toBeEnabled();
    expect(screen.queryByText(WHY)).toBeNull();
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  });

  it("takes no job from the adapter or the printer form", async () => {
    const printer = { id: "p1", makerspace: 1, device: "d1", machine: 3, enabled: true, auto_apply_terminal: false, created_at: "", updated_at: "", last_stop_id: null, tagged_out_since: SINCE } as PrinterBinding;
    const shown = render(<AdapterJobs makerspaceId={1} adapterId="a1" binding={binding(SINCE)} name="Laser" disabled={false} />, { wrapper });
    expect(screen.getByRole("button", { name: "Send to adapter", hidden: true })).toBeDisabled();
    expect(screen.getByText(WHY)).toBeInTheDocument();
    shown.unmount();
    render(<PrinterJobsList makerspaceId={1} machineTypeId={9} machines={[]} bindings={[printer]} deviceName={id => id} />, { wrapper });
    fireEvent.change(screen.getByLabelText("Printer"), { target: { value: "p1" } });
    expect(screen.getByRole("button", { name: "Send to printer" })).toBeDisabled();
    expect(screen.getByText(WHY)).toBeInTheDocument();
  });

  it("says what a refusal means and reads the screens again", async () => {
    answer = () => { throw new StructuredApiError(409, { detail: "x", code: "machine_tagged_out" }); };
    const read = vi.spyOn(client, "invalidateQueries");
    render(controls(binding(null)), { wrapper });
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Resume" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This machine is tagged out for safety. Nothing was started.");
    expect(read).toHaveBeenCalledWith({ queryKey: ["device-adapters"] });
  });

  it("does not claim a cancelled old command was sent", async () => {
    answer = () => ({ id: "c1", status: "failed", result_code: "machine_tagged_out" });
    render(controls(binding(null)), { wrapper });
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Resume" }));
    expect(await screen.findByText("Resume was not carried out: a tag-out cancelled it.")).toBeInTheDocument();
  });

  it.each([[true, "A stop was sent to its adapter, but it is not confirmed."], [false, "A stop could not be sent for everything on it."]])(
    "tells the person tagging out that it may still be running (%s)", async (queued, sentence) => {
      answer = () => ({ tagged_out: true, can_tag_out: true, can_release: false, history: [], may_still_run: true, stop_queued: queued,
        current: { id: 1, reason: "Lens", started_at: SINCE, ended_at: null, started_by_name: null, ended_by_name: null } });
      const read = vi.spyOn(client, "invalidateQueries");
      render(<TagOutPanel makerspaceId={1} machineId={3} />, { wrapper });
      fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Lens" } });
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Tag out machine" })); });
      await waitFor(() => expect(screen.getByText("This machine may still be running. Go to it and check.")).toBeInTheDocument());
      expect(screen.getByText(sentence, { exact: false })).toBeInTheDocument();
      expect(read).toHaveBeenCalledWith({ queryKey: ["printer-bindings"] });
    });
});

describe("round 4", () => {
  it("says once that a tag-out arrived under the open screen", async () => {
    // As on the adapter card: the controls and the jobs of one machine, which must not both read it out.
    const card = (row: Binding) => <LiveAnnouncer>{controls(row)}<AdapterJobs makerspaceId={1} adapterId="a1"
      binding={{ ...row, capabilities: ["control", "job.dispatch"] }} name="Laser" disabled={false} /></LiveAnnouncer>;
    const shown = render(card(binding(null)), { wrapper });
    const log = listenToAnnouncer(announcerRegion());
    shown.rerender(card(binding(SINCE)));
    shown.rerender(card(binding(SINCE)));
    await waitFor(() => expect(log.said).toHaveLength(1));
    expect(log.said[0]).toContain(WHY);
  });

  it("tells every reader of the panel that an offline list may still let people in", async () => {
    staffRequest.mockImplementation(async () => ({ tagged_out: true, can_tag_out: true, can_release: false, history: [],
      offline_access_until: "2027-01-02T09:00:00Z",
      current: { id: 1, reason: "Lens", started_at: SINCE, ended_at: null, started_by_name: null, ended_by_name: null } }));
    render(<TagOutPanel makerspaceId={1} machineId={3} />, { wrapper });
    expect(await screen.findByText(/it may still let people in until .*2027.*Secure the machine by hand\./)).toBeInTheDocument();
  });
});

describe("round 5", () => {
  it("says that an adapter cannot be reached and that a session stayed open", async () => {
    let tagged = false;
    const row = { id: 1, reason: "Lens", started_at: SINCE, ended_at: null, started_by_name: null, ended_by_name: null };
    staffRequest.mockImplementation(async (_url: string, options?: { method?: string }) => {
      tagged ||= options?.method === "POST";
      return { tagged_out: tagged, can_tag_out: true, can_release: false, history: [], current: tagged ? row : null,
        ...(options?.method === "POST" ? { may_still_run: true, stop_queued: false, unreachable: true, session_not_closed: true } : {}) };
    });
    render(<TagOutPanel makerspaceId={1} machineId={3} />, { wrapper });
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Lens" } });
    fireEvent.click(screen.getByRole("button", { name: "Tag out machine" }));
    expect(await screen.findByText(/cannot be reached\. Go to the machine and switch it off by hand\./)).toBeInTheDocument();
    expect(screen.getByText(/a session on it could not be closed/)).toBeInTheDocument();
  });
});

describe("round 6: a tag-out that failed says which of the two is true", () => {
  const row = { id: 1, reason: "Lens", started_at: SINCE, ended_at: null, started_by_name: null, ended_by_name: null };
  it.each([
    ["a refusal", () => new StructuredApiError(409, { detail: "Refused." }), false, /NOT tagged out\. Switch it off by hand/],
    ["a server error that changed nothing", () => new StructuredApiError(500, {}), false, /NOT tagged out\./],
    ["a lost answer after the save", () => new NetworkError(), true, /This machine is tagged out\. Switch it off by hand and check it\./],
  ] as const)("%s", async (_name, failure, saved, said) => {
    let tagged = false;
    staffRequest.mockImplementation(async (_url: string, options?: { method?: string }) => {
      if (options?.method === "POST") { tagged = saved; throw failure(); }
      return { tagged_out: tagged, can_tag_out: true, can_release: false, history: [], current: tagged ? row : null };
    });
    render(<TagOutPanel makerspaceId={1} machineId={3} />, { wrapper });
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "Lens" } });
    fireEvent.click(screen.getByRole("button", { name: "Tag out machine" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(said));
  });
});

