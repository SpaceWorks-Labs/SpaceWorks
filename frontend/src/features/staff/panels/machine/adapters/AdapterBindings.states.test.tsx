import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterBindings } from "./AdapterBindings";
import { AdapterConfig } from "./AdapterConfig";
import { AdapterControls } from "./AdapterControls";
import type { AdapterSummary, AdapterSwitches, Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const switches = (over: Partial<AdapterSwitches> = {}): AdapterSwitches => ({ access: true, video: true, recording: false, kiosk: false, ...over });
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b1", target_type: "machine", machine_id: 7, target_id: "", external_ref: "", capabilities: ["status", "control"], enabled: true, status: null, ...over });
const adapter = (over: Partial<AdapterSummary> = {}): AdapterSummary => ({ online: true, offline_since: null, id: "a1", name: "Bridge", status: "active", last_seen_at: null, adapter_kind: "x", vendor: "", software_version: "",
  capabilities: [{ name: "status" }, { name: "control" }, { name: "media.snapshot" }], config_version: 1, hello_at: null, bindings: [binding()], ...over });
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const respond = (overrides: Record<string, unknown> = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${path}`;
  if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
  if (path.includes("/machines")) return { results: [{ id: 7, name: "Prusa MK4", is_active: true, machine_type: { id: 3 } }] };
  return {};
});
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => url === path && init?.method === method);

describe("AdapterBindings states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("binds a machine with the chosen capability and resets the form once it saved", async () => {
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches()} />);
    await screen.findByRole("option", { name: "Prusa MK4" });
    fireEvent.change(screen.getByLabelText("Machine"), { target: { value: "7" } });
    fireEvent.click(screen.getByLabelText("Pause, cancel and power"));
    fireEvent.click(screen.getByRole("button", { name: "Bind" }));
    await waitFor(() => expect(sent("POST", "/admin/adapters/a1/bindings")).toHaveLength(1));
    await waitFor(() => expect(screen.getByLabelText("Machine")).toHaveValue(""));
    expect(screen.getByRole("button", { name: "Bind" })).toBeDisabled();
  });

  it("offers a capability only while its child switch is on", async () => {
    const { unmount } = wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches()} />);
    expect(await screen.findByLabelText("Camera pictures")).toBeVisible();
    unmount();
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches({ video: false })} />);
    await screen.findByRole("heading", { name: "Bind a target" });
    expect(screen.queryByLabelText("Camera pictures")).toBeNull();
  });

  it("says the adapter has not declared anything yet and keeps Bind disabled", async () => {
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter({ capabilities: [], bindings: [] })} disabled={false} switches={switches()} />);
    expect(await screen.findByText(/has not said what it can do yet/)).toBeVisible();
    expect(screen.getByText("Nothing is bound yet.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Bind" })).toBeDisabled();
  });

  it("needs a door name or the bridge's name before a door can be bound", async () => {
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches()} />);
    fireEvent.change(await screen.findByLabelText("What kind of thing"), { target: { value: "door" } });
    fireEvent.click(screen.getByLabelText("Pause, cancel and power"));
    expect(screen.getByRole("button", { name: "Bind" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Door name"), { target: { value: "front" } });
    expect(screen.getByRole("button", { name: "Bind" })).toBeEnabled();
  });

  it("unbinds only after a confirmation that warns queued commands are dropped", async () => {
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches()} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Unbind/ }));
    expect(sent("DELETE", "/admin/adapter-bindings/b1")).toHaveLength(0);
    const group = screen.getByRole("dialog", { name: /^Unbind/ });
    expect(within(group).getByText("Queued commands for it are dropped.")).toBeVisible();
    fireEvent.click(within(group).getByRole("button", { name: "Keep" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Unbind/ }));
    fireEvent.click(within(screen.getByRole("dialog", { name: /^Unbind/ })).getByRole("button", { name: "Unbind" }));
    await waitFor(() => expect(sent("DELETE", "/admin/adapter-bindings/b1")).toHaveLength(1));
  });

  it("shows a refused unbind and, on a revoked adapter, offers neither bind nor unbind", async () => {
    respond({ "DELETE /admin/adapter-bindings/b1": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    const { unmount } = wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled={false} switches={switches()} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Unbind/ }));
    fireEvent.click(within(screen.getByRole("dialog", { name: /^Unbind/ })).getByRole("button", { name: "Unbind" }));
    expect(await screen.findByText("This adapter has been revoked and can no longer be used.")).toBeVisible();
    unmount();
    wrap(<AdapterBindings makerspaceId={1} adapter={adapter()} disabled switches={switches()} />);
    expect(await screen.findByRole("button", { name: /^Unbind/ })).toBeDisabled();
    expect(screen.queryByRole("heading", { name: "Bind a target" })).toBeNull();
  });
});

describe("AdapterConfig states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });
  const withConfig = (over: Partial<Binding> = {}) => binding({ effective_config: { max_session_minutes: { value: 120, source: "type" } }, ...over });
  const open = () => { fireEvent.click(screen.getByText("Safety settings")); };

  it("rejects a value outside 1 to 1440 and does not send it", async () => {
    wrap(<AdapterConfig makerspaceId={1} binding={withConfig()} name="Prusa" disabled={false} />);
    open();
    fireEvent.change(screen.getByLabelText("Where the value for Longest session (minutes) comes from"), { target: { value: "override" } });
    fireEvent.change(screen.getByLabelText("Longest session (minutes)"), { target: { value: "2000" } });
    expect(screen.getByText("Use a whole number from 1 to 1440.")).toBeVisible();
    fireEvent.submit(screen.getByRole("form", { name: /Safety settings for Prusa/ }));
    expect(sent("PUT", "/admin/adapter-bindings/b1/config")).toHaveLength(0);
    const box = screen.getByLabelText("Longest session (minutes)");
    expect(box).toHaveFocus();
    expect(box).toHaveAttribute("aria-invalid", "true");
    expect(box).toHaveAccessibleDescription("Use a whole number from 1 to 1440.");
  });

  it("starts a value on the machine type's setting and sends nothing for a key left inheriting, keeping the pointer caps", async () => {
    wrap(<AdapterConfig makerspaceId={1} binding={withConfig({ config: { laser_max_power_pct: 40 } })} name="Prusa" disabled={false} />);
    open();
    expect(screen.getAllByText(/follows the machine type/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Save safety settings" }));
    await waitFor(() => expect(sent("PUT", "/admin/adapter-bindings/b1/config")).toHaveLength(1));
    expect(JSON.parse(sent("PUT", "/admin/adapter-bindings/b1/config")[0][1].body)).toEqual({ laser_max_power_pct: 40, expected_config: { laser_max_power_pct: 40 } });
    expect(await screen.findByText("Saved.")).toBeVisible();
    // The message belongs to what was saved, so a new choice takes it away (screens-02b F28).
    fireEvent.change(screen.getByLabelText("Where the value for Longest session (minutes) comes from"), { target: { value: "override" } });
    await waitFor(() => expect(screen.queryByText("Saved.")).toBeNull());
  });

  it("shows a refused save in the form and disables saving on a revoked adapter", async () => {
    respond({ "PUT /admin/adapter-bindings/b1/config": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    const { unmount } = wrap(<AdapterConfig makerspaceId={1} binding={withConfig()} name="Prusa" disabled={false} />);
    open();
    fireEvent.click(screen.getByRole("button", { name: "Save safety settings" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This adapter has been revoked");
    unmount();
    wrap(<AdapterConfig makerspaceId={1} binding={withConfig()} name="Prusa" disabled />);
    open();
    expect(screen.getByRole("button", { name: "Save safety settings" })).toBeDisabled();
  });
});

describe("AdapterControls states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });
  const controls = (b: Binding, disabled = false) => wrap(<AdapterControls makerspaceId={1} adapterId="a1" binding={b} name="Prusa" disabled={disabled} />);

  it("renders nothing for a target that can neither be controlled nor unlocked", () => {
    const { container } = render(<QueryClientProvider client={new QueryClient()}><AdapterControls makerspaceId={1} adapterId="a1" binding={binding({ capabilities: ["status"] })} name="Prusa" disabled={false} /></QueryClientProvider>);
    expect(container).toBeEmptyDOMElement();
  });

  it("warns that cancel can stop work in progress and sends nothing until confirmed", async () => {
    respond({ "POST /admin/adapter-bindings/b1/commands": { id: "c1" } });
    controls(binding());
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
    expect(screen.getByText(/can stop work that is in progress/)).toBeVisible();
    expect(sent("POST", "/admin/adapter-bindings/b1/commands")).toHaveLength(0);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel job" }));
    await waitFor(() => expect(sent("POST", "/admin/adapter-bindings/b1/commands")).toHaveLength(1));
    expect(JSON.parse(sent("POST", "/admin/adapter-bindings/b1/commands")[0][1].body)).toMatchObject({ capability: "control", command: "cancel" });
    expect(await screen.findByText("Cancel job sent to Prusa.")).toBeVisible();
  });

  it("closes the dialog and explains an offline adapter when the command is refused", async () => {
    respond({ "POST /admin/adapter-bindings/b1/commands": new StructuredApiError(409, { detail: "x", code: "adapter_unavailable" }) });
    controls(binding());
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Pause" }));
    expect(await screen.findByText("The adapter is offline right now, so the command was not sent.")).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("disables every control on a revoked adapter", () => {
    controls(binding(), true);
    for (const name of ["Pause", "Resume", "Cancel job", "Power on", "Power off"]) expect(screen.getByRole("button", { name })).toBeDisabled();
  });
});
