import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import type { Machine, MachineType } from "../../machinesApi";
import { MachineServiceConsole } from "./MachineServiceConsole";
import { PrinterServiceConsole } from "./PrinterServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const laser: MachineType = { id: 7, slug: "laser", name: "Laser cutters", icon: "", is_builtin: false, managing_action: "manage_machines", makerspace: 1,
  capability_config: { metering_unit: "length", requires_booking: false } };
const printer = { id: 1, slug: "3d_printer", name: "3D Printer", icon: "", is_builtin: true, managing_action: "", makerspace: null,
  capability_config: { metering_unit: "weight" as const, requires_booking: false } };
const row = (id: number, title: string, status: string) => ({ id, title, status, requester_name: title, planned_quantity: "1", planned_grams: "1" });
const page = (results: object[], count = results.length) => ({ count, next: null, previous: null, results });
const gone = () => new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" });
let rows: ReturnType<typeof row>[] = [];

function Console({ kind }: { kind: "generic" | "printer" }) {
  const [draft, setDraft] = useState(blankServiceDraft);
  const shared = { makerspaceId: 1, canManage: true, pools: [], draft, setDraft };
  return kind === "generic" ? <MachineServiceConsole {...shared} machineType={laser} machines={[{ id: 12, name: "Laser A", makerspace: 1, machine_type: laser } as Machine]} />
    : <PrinterServiceConsole {...shared} printingEnabled reportsEnabled={false} machineType={printer} machines={[{ id: 12, name: "Prusa", makerspace: 1, machine_type: printer } as Machine]} />;
}
const show = (kind: "generic" | "printer") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Console kind={kind} /></QueryClientProvider>);

describe.each(["generic", "printer"] as const)("%s service queue uses the board's dialogs", kind => {
  beforeEach(() => {
    rows = [row(4, "Ana job", "in_progress"), row(5, "Ben job", "in_progress"), row(6, "Cy job", "completed")];
    staffRequest.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw Object.assign(new Error("The pool is empty."), { status: 409 });
      return path.includes("machine-service/requests?") ? page(rows) : page([]);
    });
  });

  it("starts each job's dialog clean: no typed value, no refusal from the job before (F5), no 0 minutes (F6)", async () => {
    show(kind);
    fireEvent.click((await screen.findAllByRole("button", { name: "Complete" }))[0]);
    let dialog = within(await screen.findByRole("dialog", { name: "Complete job: Ana job" }));
    expect(dialog.getByLabelText("Actual minutes")).toHaveValue("");
    expect(dialog.getByRole("button", { name: "Complete job" })).toBeDisabled();
    fireEvent.change(dialog.getByLabelText("Actual minutes"), { target: { value: "95" } });
    fireEvent.click(dialog.getByRole("button", { name: "Complete job" }));
    expect(await dialog.findByText("The pool is empty.")).toBeVisible();
    fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    fireEvent.click((await screen.findAllByRole("button", { name: "Complete" }))[1]);
    dialog = within(await screen.findByRole("dialog", { name: "Complete job: Ben job" }));
    expect(dialog.getByLabelText("Actual minutes")).toHaveValue("");
    expect(screen.queryByText("The pool is empty.")).toBeNull();
  });

  it("hands a job over with the pickup code and who collected it (F9)", async () => {
    show(kind);
    fireEvent.click(await screen.findByRole("button", { name: "Collect" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Hand over: Cy job" }));
    fireEvent.change(dialog.getByRole("textbox", { name: /Pickup code/ }), { target: { value: "4821" } });
    fireEvent.change(dialog.getByRole("textbox", { name: /Collected by/ }), { target: { value: "Sam" } });
    fireEvent.click(dialog.getByRole("button", { name: "Mark collected" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/6/collect",
      { method: "POST", body: JSON.stringify({ pickup_code: "4821", collector_name: "Sam" }) }));
  });

  it("steps back a page when acting on its last job emptied it (F18)", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (!path.includes("machine-service/requests?")) return page([]);
      if (path.endsWith("page=2")) throw gone();
      return { ...page([row(4, "Ana job", "pending")], 25), next: "p2" };
    });
    show(kind);
    await screen.findAllByText("Ana job");
    fireEvent.click(within(screen.getByRole("navigation", { name: "Pagination" })).getByRole("button", { name: "Next" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("requests?") && String(path).endsWith("page=2"))).toBe(true));
    expect((await screen.findAllByText("Ana job")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Invalid page.")).toBeNull();
  });

  it("says which machine, who and when for logged usage (F22)", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("typed-manual-usage")
      ? page([{ id: 60, machine_id: 12, duration_minutes: 45, consumed_quantity: "2", consumed_grams: "2", metering_unit: "weight", outcome: "success",
        percent_complete: 100, member_name: "Ana Lee", note: "", started_at: null, created_at: "2026-12-10T10:00:00Z" }]) : page([]));
    show(kind);
    fireEvent.click(screen.getByRole("tab", { name: "Manual usage" }));
    expect(await screen.findByText(kind === "generic" ? "45 min · Laser A" : "45 min · Prusa")).toBeVisible();
    expect(screen.getByText(/Ana Lee/)).toBeVisible();
    expect(document.querySelector("time")).toHaveAttribute("datetime", "2026-12-10T10:00:00.000Z");
  });
});
