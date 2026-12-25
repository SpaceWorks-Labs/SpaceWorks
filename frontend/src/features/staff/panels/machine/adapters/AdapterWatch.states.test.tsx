import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRef, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterWatch } from "./AdapterWatch";
import { AdapterWebhook } from "./AdapterWebhook";
import { AudioLive, AudioOptions } from "./AudioControls";
import { ShelfCalibrate } from "./ShelfCalibrate";
import { ShelfPointerLimits } from "./ShelfPointerLimits";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";
import type { AdapterSummary, Binding } from "./adaptersApi";
import type { WatchAudio } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const now = new Date().toISOString();
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b1", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate", "locate.calibrate"], enabled: true, status: null, ...over });
const camera = binding({ id: "cam", target_type: "door", target_id: "front", capabilities: ["media.snapshot"] });
const adapter = (bindings: Binding[]): AdapterSummary => ({ online: true, offline_since: null, id: "a1", name: "Bridge", status: "active", last_seen_at: null, adapter_kind: "x", vendor: "", software_version: "",
  capabilities: [], config_version: 1, hello_at: null, bindings });
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const respond = (overrides: Record<string, unknown> = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${path.split("?")[0]}`;
  if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
  if (path.includes("/inventory")) return { results: [{ id: 1, name: "Drill", storage_location: "Shelf B2" }, { id: 2, name: "Saw", storage_location: "Shelf C1" }] };
  if (path.endsWith("/poses")) return [{ id: "p1", binding: "b1", target_type: "storage_location", target_id: "Shelf B2", pose: { pan: 1, tilt: 2 }, note: "", saved_by: 1, updated_at: now }];
  if (path.endsWith("/position")) return { pose: null };
  if (path.endsWith("/deliveries")) return { results: [] };
  return {};
});
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => url === path && (init?.method ?? "GET") === method);

describe("AdapterWatch states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("says no camera is bound when none of the targets can stream or snapshot", () => {
    wrap(<AdapterWatch makerspaceId={1} adapter={adapter([binding()])} recordingEnabled={false} />);
    expect(screen.getByText("No camera is bound to this adapter.")).toBeVisible();
  });

  it.each([
    adapter([{ ...camera, enabled: false }]),
    { ...adapter([camera]), status: "revoked" as const },
  ])("prevents watch creation on an unavailable camera", row => {
    wrap(<AdapterWatch makerspaceId={1} adapter={row} recordingEnabled={false} />);
    const start = screen.getByRole("button", { name: "Start watching" });
    expect(start).toBeDisabled();
    fireEvent.submit(start.closest("form")!);
    expect(sent("POST", "/admin/adapter-bindings/cam/watch")).toHaveLength(0);
  });

  it("offers recording only while its switch is on, and explains the open-watch limit when starting is refused", async () => {
    respond({ "POST /admin/adapter-bindings/cam/watch": new StructuredApiError(429, { detail: "x", code: "adapter_watch_streams_quota_reached" }) });
    const { unmount } = wrap(<AdapterWatch makerspaceId={1} adapter={adapter([camera])} recordingEnabled={false} />);
    expect(screen.queryByLabelText(/Also record this watch/)).toBeNull();
    unmount();
    wrap(<AdapterWatch makerspaceId={1} adapter={adapter([camera])} recordingEnabled />);
    expect(screen.getByLabelText(/Also record this watch/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Start watching|Start/ }));
    expect(await screen.findByText("Too many camera watches are open at once. End one, or wait for it to expire, then try again.")).toBeVisible();
  });
});

describe("AdapterWebhook states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });
  const hook = (over: Record<string, unknown> = {}) => ({ url: "https://hooks.example/x", enabled: true, include_data: false, secret_version: 1, consecutive_failures: 0, disabled_at: null, disabled_reason: "", last_success_at: null, ...over });

  it("says the bridge polls when no webhook exists and saves a first one", async () => {
    respond({ "GET /admin/adapters/a1/webhook": new StructuredApiError(404, { detail: "none" }), "PUT /admin/adapters/a1/webhook": hook({ secret: "whsec_abc" }) });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    expect(await screen.findByText("No webhook yet. The bridge polls instead.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Endpoint URL"), { target: { value: "https://hooks.example/x" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save|^Create|^Add/ }));
    await waitFor(() => expect(sent("PUT", "/admin/adapters/a1/webhook")).toHaveLength(1));
  });

  it("rotates the secret only after confirming that the old one stops working at once", async () => {
    respond({ "GET /admin/adapters/a1/webhook": hook(), "POST /admin/adapters/a1/webhook/rotate": hook({ secret: "whsec_new" }) });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Rotate secret" }));
    expect(screen.getByText(/The old secret stops working at once\./)).toBeVisible();
    expect(sent("POST", "/admin/adapters/a1/webhook/rotate")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText(/The old secret stops working at once\./)).toBeNull();
  });

  it("offers turning it off only while enabled, and a re-enable once it switched itself off", async () => {
    respond({ "GET /admin/adapters/a1/webhook": hook({ enabled: false, disabled_reason: "Failed ten times" }) });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    expect(await screen.findByText("This webhook switched itself off.")).toBeVisible();
    expect(screen.getByText("Failed ten times")).toBeVisible();
    expect(screen.getByRole("button", { name: /^Re-enable/ })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Turn off" })).toBeNull();
  });

  it("shows a refused private address in plain words", async () => {
    respond({ "GET /admin/adapters/a1/webhook": hook(), "PUT /admin/adapters/a1/webhook": new StructuredApiError(400, { detail: "That address is private." }) });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    fireEvent.change(await screen.findByLabelText("Endpoint URL"), { target: { value: "https://10.0.0.1/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save webhook" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That address is private.");
  });
});

describe("AudioControls states", () => {
  function Harness({ canListen = true, canTalk = true, initial = {} as WatchAudio }) {
    const [value, setValue] = useState<WatchAudio>(initial);
    return <AudioOptions canListen={canListen} canTalk={canTalk} canRecord record value={value} onChange={setValue} />;
  }
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("shows no sound options at all for a camera without audio", () => {
    const { container } = render(<Harness canListen={false} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("makes push-to-talk imply listening and locks the listen box while it is on", () => {
    render(<Harness />);
    fireEvent.click(screen.getByLabelText(/Allow push-to-talk/));
    expect(screen.getByLabelText(/Listen to the device/)).toBeChecked();
    expect(screen.getByLabelText(/Listen to the device/)).toBeDisabled();
  });

  it("shows a failed talk signal as an alert and unmutes through the mute button", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "watch_ended" }));
    const mic = createRef<MediaStreamTrack | null>() as { current: MediaStreamTrack | null };
    const onMute = vi.fn();
    wrap(<AudioLive watchId="w1" talk muted onMute={onMute} mic={mic} />);
    fireEvent.click(screen.getByRole("button", { name: "Unmute" }));
    expect(onMute).toHaveBeenCalledWith(false);
    fireEvent.pointerDown(screen.getByRole("button", { name: "Hold to talk" }));
    expect(await screen.findByText("That camera watch has already ended. Start a new one.")).toBeVisible();
  });
});

describe("shelf pointer states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("rejects out-of-range laser limits, keeps the other overrides when saving and shows a refusal", async () => {
    respond({ "PUT /admin/adapter-bindings/b1/config": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    wrap(<ShelfPointerLimits makerspaceId={1} binding={binding({ config: { max_session_minutes: 30 } })} />);
    fireEvent.change(screen.getByLabelText(/Strongest laser power/), { target: { value: "150" } });
    expect(screen.getByText("Use a whole number from 1 to 100, or leave it empty.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save laser limits" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Strongest laser power/), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Save laser limits" }));
    await waitFor(() => expect(sent("PUT", "/admin/adapter-bindings/b1/config")).toHaveLength(1));
    expect(JSON.parse(sent("PUT", "/admin/adapter-bindings/b1/config")[0][1].body)).toEqual({ max_session_minutes: 30, laser_max_power_pct: 40, expected_config: { max_session_minutes: 30 } });
    expect(await screen.findByText("This adapter has been revoked and can no longer be used.")).toBeVisible();
  });

  it("walks past a location without a saved position with a note instead of pointing", async () => {
    wrap(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Walk the shelves" }));
    fireEvent.click(await screen.findByRole("button", { name: "Next location" }));
    expect(await screen.findByText("No saved position. Calibrate it first.")).toBeVisible();
    expect(sent("POST", "/admin/adapter-bindings/b1/indicate").length).toBe(1);
  });

  it("says there are no storage locations yet when no item has one", async () => {
    respond({ "GET /admin/makerspace/1/inventory": { results: [{ id: 1, name: "Drill", storage_location: "" }] } });
    wrap(<ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} />);
    expect(await screen.findByText(/No storage locations yet/)).toBeVisible();
  });

  it("keeps Indicate disabled until a target is chosen and explains an uncalibrated place", async () => {
    respond({ "POST /admin/adapter-bindings/b1/indicate": new StructuredApiError(409, { detail: "x", code: "pose_not_calibrated" }) });
    wrap(<ShelfIndicate makerspaceId={1} adapterId="a1" binding={binding()} />);
    expect(screen.getAllByRole("button", { name: "Indicate" }).at(-1)).toBeDisabled();
    await screen.findByRole("option", { name: "Shelf C1" });
    fireEvent.change(screen.getByLabelText("Storage location"), { target: { value: "Shelf C1" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Indicate" }).at(-1)!);
    expect(await screen.findByText(/No position is saved for that place yet/)).toBeVisible();
  });

  it("asks before clearing a saved position and shows a refused jog", async () => {
    respond({ "POST /admin/adapter-bindings/b1/jog": new StructuredApiError(409, { detail: "x", code: "adapter_unavailable" }), "DELETE /admin/adapter-bindings/b1/poses": undefined });
    wrap(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={binding()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Jog up" }));
    expect(await screen.findByText("The adapter is offline right now, so the command was not sent.")).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: /^Clear / }));
    expect(sent("DELETE", "/admin/adapter-bindings/b1/poses")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Clear position" }));
    await waitFor(() => expect(sent("DELETE", "/admin/adapter-bindings/b1/poses")).toHaveLength(1));
  });

  it("explains that the pointer has not reported a position and disables Save until a target is chosen", async () => {
    wrap(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={binding()} />);
    expect(await screen.findByText("The pointer has not reported a position in the last five minutes.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Save position" })).toBeDisabled();
  });
});
