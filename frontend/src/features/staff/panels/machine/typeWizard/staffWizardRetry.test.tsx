import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { StepAccess } from "./StepAccess";
import { StepBasics } from "./StepBasics";
import { StepMaintenance } from "./StepMaintenance";
import { StepNotifications } from "./StepNotifications";
import type { TypeTemplate, TemplateSpec } from "./templatesApi";
import type { WizardContext } from "./wizardTypes";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...await original<typeof import("../../../../../lib/api")>(), staffRequest }));
vi.mock("../../../../machine-access/MachineAccessPanel", () => ({ MachineAccessPanel: () => null }));

const type = { id: 3, name: "Laser", slug: "laser", makerspace: 7, icon: "", is_builtin: false, managing_action: "manage_machines" };
const spec = { basics: { metering_unit: "minutes", requires_booking: false, is_public: true },
  maintenance: [{ title: "Check lens", trigger: "days", interval: 7 }] } as TemplateSpec;
const ctx: WizardContext = { makerspaceId: 7, machineType: type, spec, prefill: null, enabledFeatures: [],
  machineServiceEnabled: false, printerAdapter: false, hrefFor: tab => tab, publicMachines: false };
const machines = [4, 5].map(id => ({ id, name: `Laser ${id}`, machine_type: type, is_active: true }));
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method);

function show(child: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{child}</QueryClientProvider>);
}

beforeEach(() => { staffRequest.mockReset(); });

it("reuses the created type ID when its settings fail and the operator retries", async () => {
  let patches = 0;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/apply")) return { machine_type_id: 3, prefill: {} };
    if (init?.method === "PATCH" && ++patches === 1) {
      throw new StructuredApiError(503, { code: "storage_unavailable", detail: "Settings unavailable." });
    }
    return type;
  });
  const onSaved = vi.fn();
  show(<StepBasics makerspaceId={7} template={{ key: "laser", name: "Laser", icon: "factory", spec } as TypeTemplate}
    machineType={null} machineServiceEnabled={false} publicMachines onPublicChange={vi.fn()} onSaved={onSaved} />);
  fireEvent.change(screen.getByRole("textbox", { name: "Icon" }), { target: { value: "laser" } });
  fireEvent.click(screen.getByRole("button", { name: "Create type and continue" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The type was created.");
  fireEvent.click(screen.getByRole("button", { name: "Save basics" }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
  expect(writes().map(([path, init]) => [path, init.method])).toEqual([
    ["/admin/makerspaces/7/machine-type-templates/laser/apply", "POST"],
    ["/admin/makerspace/7/machine-types/3", "PATCH"],
    ["/admin/makerspace/7/machine-types/3", "PATCH"],
  ]);
});

it("checks the stored schedule after a partial failure and after reopening the wizard", async () => {
  const active = new Set<string>();
  let refused = false;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/machines")) return { results: machines };
    if (init?.method === "POST") {
      if (path.includes("/5/") && !refused) {
        refused = true;
        throw new StructuredApiError(403, { code: "permission_denied", detail: "Refused" });
      }
      active.add(path);
      return {};
    }
    return { next: null, results: active.has(path) ? [
      { is_active: true, description: "Check lens", interval_days: 7, anchor: "completion", trigger: "days" },
    ] : [] };
  });
  const first = show(<StepMaintenance ctx={ctx} />);
  const create = await screen.findByRole("button", { name: "Create on every machine" });
  await waitFor(() => expect(create).toBeEnabled());
  fireEvent.click(create);
  expect(await screen.findByRole("alert")).toHaveTextContent("Laser 5");
  fireEvent.click(screen.getByRole("button", { name: "Create on every machine" }));
  expect(await screen.findByText("Created")).toBeVisible();
  first.unmount();
  show(<StepMaintenance ctx={ctx} />);
  const reopened = await screen.findByRole("button", { name: "Create on every machine" });
  await waitFor(() => expect(reopened).toBeEnabled());
  fireEvent.click(reopened);
  expect(await screen.findByText("Created")).toBeVisible();
  expect(writes().map(([path]) => path)).toEqual([
    "/admin/makerspaces/7/machines/4/maintenance/schedules/",
    "/admin/makerspaces/7/machines/5/maintenance/schedules/",
    "/admin/makerspaces/7/machines/5/maintenance/schedules/",
  ]);
});

it("confirms before opening access and displays the machine that was refused", async () => {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!init?.method) return { results: machines };
    if (path.includes("/5/")) throw new StructuredApiError(409, { code: "machine_retired", detail: "Machine is retired." });
    return {};
  });
  show(<StepAccess ctx={ctx} />);
  const open = await screen.findByRole("button", { name: "Open every machine of this type" });
  await waitFor(() => expect(open).toBeEnabled());
  fireEvent.click(open);
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("2 machines will be open to every active member.")).toBeVisible();
  expect(writes()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "Open machines" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Laser 5");
  expect(writes()).toHaveLength(2);
});

it("clears the Add recipient editor only after the rule is saved", async () => {
  const response = { features: [{ key: "printing", events: ["submitted"] }], rules: [],
    roles: [{ id: 2, slug: "member", name: "Member" }], users: [] };
  staffRequest.mockResolvedValue(response);
  show(<StepNotifications ctx={ctx} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add a recipient" }));
  const selects = screen.getAllByRole("combobox");
  fireEvent.change(selects[0], { target: { value: "members" } });
  const add = screen.getByRole("button", { name: "Add for this type" });
  expect(add).toBeEnabled();
  fireEvent.click(add);
  await waitFor(() => expect(add).not.toBeInTheDocument());
  expect(writes()).toHaveLength(1);
});
