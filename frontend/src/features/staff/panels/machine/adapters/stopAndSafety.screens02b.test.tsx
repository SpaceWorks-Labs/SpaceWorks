import { onlineManager, QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterConfig } from "./AdapterConfig";
import { AdapterControls } from "./AdapterControls";
import { AdapterTypeProfiles } from "./AdapterTypeProfiles";
import { AdapterWebhook } from "./AdapterWebhook";
import { adapterKeys, type AdapterSummary, type Binding } from "./adaptersApi";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

let client: QueryClient;
const show = (ui: ReactNode) => render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const down = () => new StructuredApiError(503, { detail: "Try later." });
const body = (init?: RequestInit) => JSON.parse(String(init?.body));
const sent = (method: string) => staffRequest.mock.calls.filter(([, init]) => init?.method === method).map(([, init]) => body(init));
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate"], enabled: true, status: null, ...over });
beforeEach(() => { staffRequest.mockReset(); client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } }); });
afterEach(() => { onlineManager.setOnline(true); });

describe("a stop that failed is never hidden (screens-02b-r2 F5)", () => {
  const pose = { id: "p1", binding: "b2", target_type: "storage_location", target_id: "Shelf B2", pose: {}, note: "", saved_by: 1, updated_at: "2026-12-10T09:00:00Z" };
  const stock = { count: 2, next: null, previous: null, results: [{ id: 1, name: "Drill", storage_location: "Shelf B2" }, { id: 2, name: "Saw", storage_location: "Shelf C1" }] };
  let stopWorks = false;
  beforeEach(() => { stopWorks = false; staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") { if (!stopWorks && body(init).mode === "clear") throw down(); return { status: "succeeded", result_code: "" }; }
    return String(path).includes("/poses") ? [pose] : stock;
  }); });
  const walk = async () => {
    show(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />);
    const start = await screen.findByRole("button", { name: "Walk the shelves" });
    await waitFor(() => expect(client.isFetching()).toBe(0));
    fireEvent.click(start);
    await screen.findByText("Sent");
  };

  it("the shelf walk stays, says the pointer may still be on, and ends once a second Stop works", async () => {
    await walk();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/The pointer may still be on\..*Press Stop again\..*Try later\./);
    // The next shelf has no saved position, so nothing replaces the light: the warning stays.
    fireEvent.click(screen.getByRole("button", { name: "Next location" }));
    expect(screen.getByRole("alert")).toHaveTextContent("The pointer may still be on.");
    stopWorks = true;
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("button", { name: "Walk the shelves" })).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(sent("POST").at(-1)).toMatchObject({ mode: "clear", target_id: "Shelf B2" });
  });

  it("offline, Stop fails at once instead of waiting for the connection", async () => {
    await walk();
    onlineManager.setOnline(false);
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The pointer may still be on.");
  });

  it("the single pointer says the same and keeps Stop", async () => {
    show(<ShelfIndicate makerspaceId={1} adapterId="a1" binding={binding()} />);
    const target = await screen.findByLabelText("Storage location");
    await waitFor(() => expect(target).toHaveTextContent("Shelf B2"));
    fireEvent.change(target, { target: { value: "Shelf B2" } });
    fireEvent.click(screen.getByRole("button", { name: "Indicate" }));
    await screen.findByText("Sent to the pointer.");
    fireEvent.click(screen.getByRole("button", { name: "Stop pointing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The pointer may still be on.");
    expect(screen.getByRole("button", { name: "Stop pointing" })).toBeEnabled();
  });

  it.each(["Pause", "Cancel job", "Power off"])("%s on a machine says the machine may still be on and what to do", async name => {
    staffRequest.mockRejectedValue(down());
    show(<AdapterControls makerspaceId={1} adapterId="a1" binding={binding({ capabilities: ["control"] })} name="Laser" disabled={false} />);
    fireEvent.click(screen.getByRole("button", { name }));
    if (name !== "Pause") fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/The machine may still be on\..*use its own stop button or power switch/);
  });

  it("a failed Resume is an ordinary error", async () => {
    staffRequest.mockRejectedValue(down());
    show(<AdapterControls makerspaceId={1} adapterId="a1" binding={binding({ capabilities: ["control"] })} name="Laser" disabled={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Resume" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Resume" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Try later\.$/);
  });
});

describe("safety values on screen are the stored ones (screens-02b-r2 F2)", () => {
  const types = { count: 1, results: [{ id: 9, name: "Laser" }] };

  it("offline there is no Save for a profile that never loaded", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (String(path).includes("adapter-profile")) return never(); return types; });
    const first = show(<AdapterTypeProfiles makerspaceId={1} />);
    await screen.findByText("Laser");
    first.unmount();
    client.removeQueries({ queryKey: adapterKeys.profile(1, 9) });
    onlineManager.setOnline(false);
    show(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("Laser"));
    expect(screen.queryByRole("button", { name: "Save defaults", hidden: true })).toBeNull();
  });

  it("the edit after a save starts from what was saved, also when the reload never answers", async () => {
    let gets = 0;
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (!String(path).includes("adapter-profile")) return types;
      if (init?.method === "PUT") return { machine_type_id: 9, config: body(init), updated_at: "y" };
      return ++gets > 1 ? never() : { machine_type_id: 9, config: { require_area_clear: false, max_session_minutes: 30 }, updated_at: "x" };
    });
    show(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("Laser"));
    fireEvent.click(await screen.findByLabelText(/Work area must/));
    fireEvent.click(screen.getByRole("button", { name: "Save defaults" }));
    await screen.findByText("Saved.");
    expect(screen.getByLabelText(/Work area must/)).toBeChecked();
    fireEvent.change(screen.getByLabelText(/Longest session/), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save defaults" }));
    await waitFor(() => expect(sent("PUT")).toHaveLength(2));
    expect(sent("PUT")[1]).toMatchObject({ require_area_clear: true, max_session_minutes: 60 });
  });

  it("one target's settings keep the saved override while the reload hangs", async () => {
    const stored = binding({ capabilities: ["control"], config: {}, effective_config: {} });
    client.setQueryData(adapterKeys.detail(1, "a1"), { id: "a1", bindings: [stored] } as unknown as AdapterSummary);
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PUT"
      ? Promise.resolve({ id: "b2", config: body(init), effective_config: { require_area_clear: { value: true, source: "binding" } } }) : never());
    const Host = () => {
      const adapter = useQuery<AdapterSummary>({ queryKey: adapterKeys.detail(1, "a1"), queryFn: () => staffRequest("/admin/adapters/a1") });
      return adapter.data ? <AdapterConfig makerspaceId={1} binding={adapter.data.bindings[0]} name="Laser" disabled={false} /> : null;
    };
    show(<Host />);
    fireEvent.click(await screen.findByText("Safety settings"));
    fireEvent.change(screen.getByLabelText("Work area must be confirmed clear before it starts"), { target: { value: "yes" } });
    fireEvent.click(screen.getByRole("button", { name: "Save safety settings" }));
    await screen.findByText("Saved.");
    expect(screen.getByLabelText("Work area must be confirmed clear before it starts")).toHaveValue("yes");
  });

  it("offline, no webhook is offered for creation before it is known that none exists", async () => {
    onlineManager.setOnline(false);
    show(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    expect(screen.queryByRole("button", { name: "Create webhook" })).toBeNull();
  });
});
