import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { ImportReviewQueue } from "../ImportReviewQueue";
import { MemberUnitField } from "../MemberUnitField";
import { PlanUnitsField } from "../PlanUnitsField";
import { StaffUnitScopeField } from "../StaffUnitScopeField";
import { UnitEditDialog } from "../UnitEditDialog";
import { UnitLevelsEditor } from "../UnitLevelsEditor";
import { UnitSwitchesSettings } from "../UnitSwitchesSettings";
import { type ImportReviewRow, type MemberUnitDetail, type MemberUnitList, unitKeys } from "../unitsApi";

vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(),
  staffRequest: vi.fn<typeof staffRequest>(),
}));

const request = vi.mocked(staffRequest);
const base = "/admin/makerspaces/7";
const unit: MemberUnitDetail = { id: 2, parent_id: null, name: "North", slug: "north", code: "NORTH", level: 0,
  level_name: "Area", path: "/NORTH/", sort_order: 0, archived: false, has_payment_instructions: false,
  payment_instructions: "", effective_payment_instructions: "", effective_instructions_unit_id: null };
const tree: MemberUnitList = { levels: ["Area"], templates: [], units: [unit], limit: null, used: 1, scoped: false };
const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "Unit settings are temporarily unavailable." });
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." });

function mount(node: ReactNode) {
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(cache, "invalidateQueries");
  render(<QueryClientProvider client={cache}>{node}</QueryClientProvider>);
  return { cache, invalidate };
}

const writes = () => request.mock.calls.filter(([, init]) => init?.method);
beforeEach(() => { request.mockReset(); });

it.each([
  ["member assignment", <MemberUnitField makerspaceId={7} membershipId={11} />, "Save unit", "/memberships/11/unit", '{"unit_id":2}'],
  ["staff scope", <StaffUnitScopeField makerspaceId={7} membershipId={11} name="Ada" />, "Save unit limit", "/staff/11/unit-scope", '{"unit_id":2}'],
  ["plan availability", <PlanUnitsField makerspaceId={7} planId={4} planName="Workshop" />, "Save units", "/membership-plans/4/units", '{"unit_ids":[2]}'],
] as const)("keeps the chosen unit on Retry and withholds Retry after a 403 for %s", async (kind, ui, save, endpoint, body) => {
  const errors = [outage, permission];
  request.mockImplementation(async (path, init) => {
    if (init?.method) throw errors.shift();
    if (path === `${base}/member-units`) return tree;
    return kind === "plan availability" ? { unit_ids: [] } : { membership_id: 11, unit: null };
  });
  const { cache, invalidate } = mount(ui);
  if (kind === "plan availability") fireEvent.click(await screen.findByRole("checkbox", { name: /North/ }));
  else {
    await screen.findByRole("option", { name: /North/ });
    fireEvent.change(screen.getByRole("combobox", { name: kind === "member assignment" ? "Unit" : "Limited to" }), { target: { value: "2" } });
  }
  fireEvent.click(screen.getByRole("button", { name: save }));
  expect(await screen.findByText("Unit settings are temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual(Array.from({ length: 2 }, () => [`${base}${endpoint}`, { method: "PUT", body }]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("hides the plan unit editor when membership units are off", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled", detail: "membership.units is turned off for this makerspace." }));
  const { cache } = mount(<PlanUnitsField makerspaceId={7} planId={4} planName="Workshop" />);
  await waitFor(() => expect(cache.getQueryState(unitKeys.planUnits(7, 4))?.error).toMatchObject({ status: 404, code: "feature_disabled" }));
  expect(screen.queryByText("Units offering Workshop")).toBeNull();
  expect(screen.queryByRole("button", { name: "Save units" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("edits an existing unit without rewriting its unchanged code, and retries the outage", async () => {
  const saved = { ...unit, name: "North Hall" };
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return unit;
    if (++attempts === 1) throw outage;
    return saved;
  });
  const changed = vi.fn<(value: MemberUnitDetail) => void>();
  const { cache } = mount(<UnitEditDialog makerspaceId={7} target={{ kind: "edit", unit }} units={[unit]} levels={["Area"]}
    onClose={vi.fn<() => void>()} onSaved={changed} />);
  fireEvent.change(await screen.findByRole("textbox", { name: "Name" }), { target: { value: "  North Hall  " } });
  fireEvent.click(screen.getByRole("button", { name: "Save unit" }));
  expect(await screen.findByText("Unit settings are temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  expect(changed.mock.calls[0][0]).toEqual(saved);
  expect(writes()).toEqual(Array.from({ length: 2 }, () => [`${base}/member-units/2`, {
    method: "PATCH", body: '{"name":"North Hall","sort_order":0,"payment_instructions":""}',
  }]));
});

it("keeps the removed-level draft but offers no Retry when the level is in use", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { code: "member_unit_levels_in_use", detail: "A unit already uses a level you are removing." }));
  const { cache, invalidate } = mount(<UnitLevelsEditor makerspaceId={7} levels={["Area", "Chapter"]} templates={[]} />);
  fireEvent.click(screen.getByRole("button", { name: "Remove level 2" }));
  fireEvent.click(screen.getByRole("button", { name: "Save level names" }));
  expect(await screen.findByText("A unit still sits on a level you are removing.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "member_unit_levels_in_use" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByLabelText("Level 2")).toBeNull();
  expect(request).toHaveBeenCalledExactlyOnceWith(`${base}/member-unit-levels`, { method: "PUT", body: '{"levels":["Area"]}' });
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries unit switch outages and leaves the saved switches checked on refusal", async () => {
  const refusals = [outage, permission];
  request.mockImplementation(async (path, init) => {
    if (init?.method) throw refusals.shift();
    return path === `${base}/member-units` ? tree : { features_version: "v1" };
  });
  const { cache, invalidate } = mount(<UnitSwitchesSettings space={{ id: 7, enabled_features: ["other", "membership.units", "membership.unit_scoped_staff"] }} />);
  const toggle = screen.getByRole("checkbox", { name: "Use member units" });
  fireEvent.click(toggle);
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Switch off" }));
  expect(await screen.findByText("Unit settings are temporarily unavailable.")).toBeVisible();
  // The first mutation is the question, which reads who is limited now; the two writes follow it.
  expect(cache.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Switch off" }));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[2].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(toggle).toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Allow unit limits on staff" })).toBeChecked();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual(Array.from({ length: 2 }, () => [base, { method: "PATCH", body: '{"expected_features_version":"v1","enabled_features_add":[],"enabled_features_remove":["membership.units","membership.unit_scoped_staff"],"confirm_staff_limits":true}' }]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries the same import rejection after an outage and refreshes the queue on success", async () => {
  const row: ImportReviewRow = { id: 8, unit_id: 2, review_status: "held", row_status: "pending", name: "Ada", email: "a***@example.org", created_at: "2026-11-01" };
  let attempts = 0;
  request.mockImplementation(async (path, init) => {
    if (init?.method) {
      if (++attempts === 1) throw outage;
      return { id: 8, review_status: "rejected" };
    }
    if (path === `${base}/member-units`) return tree;
    const results = attempts === 2 ? [] : [row];
    return { count: results.length, next: null, previous: null, results };
  });
  const { cache, invalidate } = mount(<ImportReviewQueue makerspaceId={7} />);
  fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
  const dialog = screen.getByRole("dialog", { name: "Reject this imported row?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
  expect(await within(dialog).findByText("Unit settings are temporarily unavailable.")).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Nothing waiting for review.")).toBeVisible();
  expect(writes()).toEqual(Array.from({ length: 2 }, () => [`${base}/member-import-reviews/8/reject`, { method: "POST" }]));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: unitKeys.reviews(7) });
});
