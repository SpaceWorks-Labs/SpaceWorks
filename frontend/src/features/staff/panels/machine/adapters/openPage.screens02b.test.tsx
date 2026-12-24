/** screens-02b-r3 F1: a page left open never puts back what a colleague changed. */
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { createQueryClient } from "../../../../../lib/queryClient";
import { AdapterConfig } from "./AdapterConfig";
import { AdapterTypeProfiles } from "./AdapterTypeProfiles";
import { adapterKeys, type AdapterSummary, type Binding } from "./adaptersApi";
import { ShelfPointerLimits } from "./ShelfPointerLimits";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const stale = () => new StructuredApiError(409, { code: "stale_version", detail: "Someone changed this." });
const body = (init?: RequestInit) => JSON.parse(String(init?.body));
const puts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT").map(([, init]) => body(init));
const types = { count: 1, next: null, previous: null, results: [{ id: 9, name: "Laser", slug: "laser", icon: "", is_builtin: true, makerspace: null, capability_config: {} }] };
const show = (ui: ReactNode) => render(<QueryClientProvider client={createQueryClient()}>{ui}</QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); });

describe("a colleague saved first", () => {
  it("the type profile is refused, shows the colleague's tick, keeps the typed minutes, and the next save holds both", async () => {
    let row = { machine_type_id: 9, config: { max_session_minutes: 30 } as object, updated_at: "t1" };
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (!String(path).includes("adapter-profile")) return types;
      if (init?.method !== "PUT") return row;
      const { expected_updated_at: seen, ...config } = body(init);
      if (seen !== row.updated_at) throw stale();
      return (row = { ...row, config, updated_at: "t3" });
    });
    show(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("Laser"));
    fireEvent.change(await screen.findByLabelText(/Longest session/), { target: { value: "60" } });
    row = { ...row, config: { max_session_minutes: 30, require_area_clear: true }, updated_at: "t2" };
    fireEvent.click(screen.getByRole("button", { name: "Save defaults" }));
    expect(await screen.findByText(/Someone changed this while you were editing/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText(/Work area must/)).toBeChecked());
    expect(screen.getByLabelText(/Longest session/)).toHaveValue("60");
    fireEvent.click(screen.getByRole("button", { name: "Save defaults" }));
    await screen.findByText("Saved.");
    expect(row.config).toMatchObject({ max_session_minutes: 60, require_area_clear: true });
  });

  it("one target's settings and laser limits say which config they were built on, and keep what was typed", async () => {
    let config: object = {};
    const adapter = () => ({ id: "a1", bindings: [{ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf", external_ref: "", capabilities: ["locate.indicate"],
      enabled: true, status: null, config, effective_config: {} } as Binding] }) as unknown as AdapterSummary;
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method !== "PUT") return adapter();
      const { expected_config: seen, ...next } = body(init);
      if (JSON.stringify(seen) !== JSON.stringify(config)) throw stale();
      config = next; return { id: "b2", config, effective_config: {} };
    });
    const Host = () => {
      const query = useQuery<AdapterSummary>({ queryKey: adapterKeys.detail(1, "a1"), queryFn: () => staffRequest("/admin/adapters/a1") });
      return query.data ? <><AdapterConfig makerspaceId={1} binding={query.data.bindings[0]} name="Laser" disabled={false} /><ShelfPointerLimits makerspaceId={1} binding={query.data.bindings[0]} /></> : null;
    };
    show(<Host />);
    fireEvent.change(await screen.findByLabelText(/Longest time it may stay on/), { target: { value: "20" } });
    config = { laser_max_power_pct: 10 };
    fireEvent.click(screen.getByRole("button", { name: "Save laser limits" }));
    await waitFor(() => expect(screen.getByLabelText(/Strongest laser power/)).toHaveValue("10"));
    expect(screen.getByLabelText(/Longest time it may stay on/)).toHaveValue("20");
    fireEvent.click(screen.getByRole("button", { name: "Save laser limits" }));
    await waitFor(() => expect(config).toEqual({ laser_max_power_pct: 10, max_on_seconds: 20 }));
    await screen.findByText("Saved.");
    fireEvent.click(screen.getByText("Safety settings"));
    fireEvent.click(screen.getByRole("button", { name: "Save safety settings" }));
    await waitFor(() => expect(puts().at(-1)).toEqual({ laser_max_power_pct: 10, max_on_seconds: 20, expected_config: { laser_max_power_pct: 10, max_on_seconds: 20 } }));
  });
});
