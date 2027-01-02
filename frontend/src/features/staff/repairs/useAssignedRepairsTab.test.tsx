import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

import type { Makerspace } from "../panels/shared";
import { filterTabsByEnabledModules } from "../staffTabs";
import { RepairsPanel } from "./RepairsPanel";
import { useAssignedRepairsTab } from "./useAssignedRepairsTab";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

// Only the machine switches are on: an inventory manager's own areas have no repairs page here.
const space = { id: 4, name: "Lab", slug: "lab", enabled_modules: ["machines"],
  enabled_features: ["machines.maintenance", "machines.repairs"] } as unknown as Makerspace;
const ACTIONS = ["edit_inventory"];
const order = { id: 31, subject_label: "Laser A", title: "Replace belt", status: "open", due_on: null, my_moves: ["in_progress"] };
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const wrap = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{children}</MemoryRouter></QueryClientProvider>;
const shown = filterTabsByEnabledModules(["inventory", "repairs"], space, ACTIONS);
const tabs = (wanted = false) => renderHook(() => useAssignedRepairsTab(space, ["inventory", "repairs"], shown, wanted), { wrapper: wrap });

beforeEach(() => { api.staffRequest.mockReset(); });

it("opens the tab for whoever has an assigned order, and only then", async () => {
  expect(shown).not.toContain("repairs");
  api.staffRequest.mockResolvedValue(page([order]));
  const assigned = tabs();
  await waitFor(() => expect(assigned.result.current).toContain("repairs"));
  expect(api.staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/work-orders?assignee=me&status=open,in_progress,on_hold");

  api.staffRequest.mockReset().mockResolvedValue(page([]));
  const none = tabs(true);
  expect(none.result.current).toContain("repairs"); // a link to the tab is not turned away before the answer
  await waitFor(() => expect(none.result.current).not.toContain("repairs"));
});

it("asks nothing when the role has no repairs tab or the tab is already open", () => {
  renderHook(() => useAssignedRepairsTab(space, ["inventory"], ["inventory"], true), { wrapper: wrap });
  renderHook(() => useAssignedRepairsTab(space, ["repairs"], ["repairs"], true), { wrapper: wrap });
  expect(api.staffRequest).not.toHaveBeenCalled();
});

it("shows only the assigned orders there: no queue, no other view, no other request", async () => {
  api.staffRequest.mockResolvedValue(page([order]));
  render(<RepairsPanel makerspace={space} actions={ACTIONS} />, { wrapper: wrap });
  expect(await screen.findByText("Replace belt")).toBeVisible();
  expect(screen.getByRole("heading", { level: 1, name: "My jobs" })).toBeVisible();
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.queryByRole("button", { name: "New repair job" })).toBeNull();
  expect(api.staffRequest.mock.calls.every(([path]) => String(path).includes("/work-orders?assignee=me"))).toBe(true);
});
