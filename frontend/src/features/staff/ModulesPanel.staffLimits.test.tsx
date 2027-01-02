import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { StructuredApiError } from "../../lib/api";
import { ModulesPanel } from "./ModulesPanel";
import { SpacePacksPanel } from "./SpacePacksPanel";
import { row, rolesData } from "./modules/test/moduleFixtures";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), staffRequest: request }));
const wrap = (node: React.ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const writes = () => request.mock.calls.filter(([, init]) => init?.method === "POST" || init?.method === "PATCH").map(([, init]) => JSON.parse(String(init.body)));

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method) return {};
    if (path.endsWith("/modules")) return { deployment: null, profiles: [], limited_staff: { units: ["Asha"], groupings: [] }, groups: [
      { key: "members", label: "Members", description: "", always_on: false, installed_count: 1, module_count: 1, modules: [row("membership", "Membership", { installed: true })] }] };
    if (path.endsWith("/roles")) return rolesData;
    return { id: 7, features_version: "v1", enabled_modules: ["membership"], enabled_features: ["membership.units", "membership.unit_scoped_staff"] };
  });
});

it("switching the unit limit off on the Modules page asks first and sends nothing until then (screens-04-r2 F1)", async () => {
  wrap(<ModulesPanel makerspaceId={7} />);
  fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "unit-scoped staff" } });
  fireEvent.click(await screen.findByRole("switch", { name: /Unit-scoped staff/i }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/^1 staff member limited to a unit will see .* Who gains access: Asha\./)).toBeVisible();
  expect(writes()).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Switch off" }));
  await waitFor(() => expect(writes()).toEqual([expect.objectContaining({ enabled_features_remove: ["membership.unit_scoped_staff"], confirm_staff_limits: true, staff_limits_shown: { units: ["Asha"] } })]));
});

it("asks the server again who is limited, however fresh the page is (screens-04-r3 F3)", async () => {
  let units: string[] = [];
  const answer = request.getMockImplementation()!;
  request.mockImplementation(async (path: string, init?: RequestInit) =>
    path.endsWith("/modules") ? { ...await answer(path, init), limited_staff: { units, groupings: [] } } : answer(path, init));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })}><ModulesPanel makerspaceId={7} /></QueryClientProvider></MemoryRouter>);
  fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "unit-scoped staff" } });
  const toggle = await screen.findByRole("switch", { name: /Unit-scoped staff/i });
  units = ["Mina"]; // a colleague limits Mina while this page is open
  fireEvent.click(toggle);
  expect(within(await screen.findByRole("dialog")).getByText(/Who gains access: Mina\./)).toBeVisible();
});

it("a pack that lifts a limit is applied only after the person agrees to who gains access", async () => {
  let posts = 0;
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (!init?.method) return { count: 0, next: null, previous: null, results: [] };
    posts += 1;
    if (posts === 2) throw new StructuredApiError(409, { code: "staff_limits_confirmation_required", detail: "1 staff member will see every member: Asha.", count: 1, staff: ["Asha"], staff_limits: { units: ["Asha"] } });
    return { base_checksum: "b1", applied: posts > 2, changes: [{ section: "features", key: "features", before: [1], after: [] }] };
  });
  wrap(<SpacePacksPanel makerspaceId={7} isSuperadmin={false} />);
  fireEvent.change(screen.getByLabelText("Space pack JSON"), { target: { value: "{}" } });
  fireEvent.click(screen.getByRole("button", { name: "Preview import" }));
  const apply = await screen.findByRole("button", { name: "Apply reviewed pack" });
  await waitFor(() => expect(apply).toBeEnabled());
  fireEvent.click(apply);
  const dialog = await screen.findByRole("dialog", { name: "Lift the limits on staff?" });
  expect(within(dialog).getByText(/every member: Asha/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Apply reviewed pack" }));
  expect(await screen.findByText("Pack applied.")).toBeVisible();
  expect(writes().map(body => body.confirm_staff_limits ?? false)).toEqual([false, false, true]);
  expect(writes()[2].staff_limits_shown).toEqual({ units: ["Asha"] });
});
