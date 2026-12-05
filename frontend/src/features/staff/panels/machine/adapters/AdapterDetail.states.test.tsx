import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterDetail } from "./AdapterDetail";
import type { AdapterSummary, AdapterSwitches } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const switches: AdapterSwitches = { access: true, video: true, recording: false, kiosk: false } as AdapterSwitches;
const adapter = (over: Partial<AdapterSummary> = {}): AdapterSummary => ({ online: true, offline_since: null, id: "a1", name: "Workshop bridge", status: "active", last_seen_at: null, adapter_kind: "fdm_printer",
  vendor: "", software_version: "", capabilities: [{ name: "status" }], config_version: 1, hello_at: null, bindings: [], ...over });
const serve = (row: AdapterSummary, overrides: Record<string, unknown> = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${path}`;
  if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
  if (path === "/admin/adapters/a1") return row;
  return { results: [] };
});
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter><AdapterDetail makerspaceId={1} adapterId="a1" switches={switches} onBack={vi.fn()} /></MemoryRouter></QueryClientProvider>);

describe("AdapterDetail states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("shows a revoked adapter with a banner and no way to revoke it again", async () => {
    serve(adapter({ status: "revoked", online: false }));
    show();
    expect(await screen.findByText("This adapter is revoked.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Revoke adapter/ })).toBeNull();
  });

  it("revokes only after a confirmation and shows a refusal as a banner", async () => {
    serve(adapter(), { "POST /admin/devices/a1/revoke": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    show();
    fireEvent.click(await screen.findByRole("button", { name: /Revoke adapter/ }));
    expect(staffRequest.mock.calls.some(([path]) => path === "/admin/devices/a1/revoke")).toBe(false);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke adapter" }));
    expect(await screen.findByText("Couldn't revoke.")).toBeVisible();
    expect(screen.getByText("This adapter has been revoked and can no longer be used.")).toBeVisible();
  });

  it("offers the shelf pointer tab only for an adapter that can calibrate or indicate", async () => {
    serve(adapter());
    const { unmount } = show();
    await screen.findByText("Workshop bridge");
    expect(screen.queryByRole("tab", { name: "Shelf pointer" })).toBeNull();
    unmount();
    serve(adapter({ bindings: [{ id: "b", target_type: "storage_location", machine_id: null, target_id: "S", external_ref: "", capabilities: ["locate.indicate"], enabled: true, status: null }] }));
    show();
    await waitFor(() => expect(screen.getByRole("tab", { name: "Shelf pointer" })).toBeVisible());
  });
});
