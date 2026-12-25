import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { GroupingsSwitches } from "./GroupingsSwitches";
import { GroupingsSettings } from "./GroupingsSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, memberRequest: vi.fn() }));
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const dimension = { id: 3, name: "Region", slug: "region", kind: "list", ask_on_join: false, required_on_join: false, archived: false,
  values: [{ id: 10, name: "South", path: "/3/10/", archived: false, parent_id: null }] };
const patches = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH" || init?.method === "POST");

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => String(path).endsWith("grouping-dimensions") ? { dimensions: [dimension], scoped_dimension_ids: [] } : String(path).endsWith("smart-groups") ? []
    : String(path).endsWith("/modules") ? { groups: [], limited_staff: { units: [], groupings: ["Ravi"] } } : { features_version: "v1" });
});

describe("groupings switches (UX-B 1.0.0)", () => {
  it("switching groupings on saves at once, switching off asks first and names the effect on scoped staff", async () => {
    wrap(<GroupingsSwitches space={{ id: 7, enabled_features: ["membership.groupings", "membership.grouping_scoped_staff"] }} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Use member groupings" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText(/^1 staff member limited to a grouping will see the personal details of every member\. Who gains access: Ravi\./)).toBeInTheDocument();
    expect(patches()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Switch off" }));
    await waitFor(() => expect(patches()).toHaveLength(1));
    expect(JSON.parse(String(patches()[0][1].body))).toEqual({ expected_features_version: "v1", enabled_features_add: [], enabled_features_remove: ["membership.groupings", "membership.grouping_scoped_staff"], confirm_staff_limits: true, staff_limits_shown: { groupings: ["Ravi"] } });
  });
  it("Cancel leaves the switch on and sends nothing", async () => {
    wrap(<GroupingsSwitches space={{ id: 7, enabled_features: ["membership.groupings"] }} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Use member groupings" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(patches()).toHaveLength(0);
    expect(screen.getByRole("checkbox", { name: "Use member groupings" })).toBeChecked();
  });
  it("shows a refused switch-off inside the dialog", async () => {
    staffRequest.mockImplementation(async (_p: string, init?: RequestInit) => { if (init?.method === "PATCH") throw apiError(403, { code: "setting_not_delegated", detail: "Only a Space Manager can change this." }); return { features_version: "v1" }; });
    wrap(<GroupingsSwitches space={{ id: 7, enabled_features: ["membership.groupings"] }} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Use member groupings" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Switch off" }));
    expect(await within(dialog).findByText("Only a Space Manager can change this.")).toBeInTheDocument();
  });
});

describe("grouping archive confirmation (UX-B 1.0.0)", () => {
  it("lists archived values and restores them through the grouping command", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("grouping-dimensions?archived=1")) {
        return { dimensions: [{ ...dimension, values: [{ ...dimension.values[0], archived: true }] }], scoped_dimension_ids: [] };
      }
      if (path.endsWith("grouping-dimensions")) return { dimensions: [dimension], scoped_dimension_ids: [] };
      return [];
    });
    wrap(<GroupingsSettings makerspaceId={7} canManage />);
    fireEvent.click(await screen.findByRole("button", { name: "Archived groupings" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore Region · South" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/grouping-values/10/restore", { method: "POST" }));
  });

  it("confirms smart group archive before sending it", async () => {
    staffRequest.mockImplementation(async (path: string) => path.endsWith("grouping-dimensions")
      ? { dimensions: [dimension], scoped_dimension_ids: [] }
      : path.endsWith("smart-groups") ? [{ id: 6, name: "Active members", definition: { field: "status", op: "in", value: ["active"] }, archived: false }] : {});
    wrap(<GroupingsSettings makerspaceId={7} canManage />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Active members" }));
    const dialog = await screen.findByRole("dialog", { name: "Archive Active members?" });
    expect(patches()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/smart-groups/6/archive", { method: "POST" }));
  });

  it("archiving a value is confirmed with what stops matching, then sent once", async () => {
    wrap(<GroupingsSettings makerspaceId={7} canManage />);
    fireEvent.click(await screen.findByRole("button", { name: "Archive South" }));
    const dialog = await screen.findByRole("dialog", { name: "Archive South?" });
    expect(within(dialog).getByText(/smart groups that use it stop matching it/)).toBeInTheDocument();
    expect(patches()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/grouping-values/10/archive", { method: "POST" }));
  });
});
