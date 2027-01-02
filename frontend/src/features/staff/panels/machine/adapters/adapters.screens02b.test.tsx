import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterCredentials } from "./AdapterCredentials";
import { AdapterDiagnostics, AdapterOfflineConfig } from "./AdapterDiagnostics";
import { AdapterJobs } from "./AdapterJobs";
import { AccessLog, dayEnd, dayStart } from "./AdapterLogLists";
import { AdapterLogs } from "./AdapterLogs";
import { AdapterArtifacts, AdapterDetections } from "./AdapterMedia";
import { AdapterWebhook } from "./AdapterWebhook";
import type { AdapterSummary, Binding } from "./adaptersApi";
import { adapterKindLabel, accessReasonLabel } from "./adapterCopy";
import { ShelfCalibrate } from "./ShelfCalibrate";
import { ShelfPointerLimits } from "./ShelfPointerLimits";
import { ShelfIndicate, ShelfWalk } from "./ShelfWalk";
import { WatchViewer, type WatchTransport } from "./WatchViewer";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const now = "2026-12-10T09:00:00Z";
const down = () => new StructuredApiError(503, { detail: "Try later." });
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b1", target_type: "machine", machine_id: 7, target_id: "", external_ref: "Prusa", capabilities: ["status"], enabled: true, status: null, ...over });
const adapter = (over: Partial<AdapterSummary> = {}): AdapterSummary => ({ online: true, offline_since: null, id: "a1", name: "Bridge", status: "active", last_seen_at: null, adapter_kind: "x", vendor: "", software_version: "",
  capabilities: [], config_version: 1, hello_at: null, bindings: [binding({ capabilities: ["diagnostics", "artifact.upload", "detection.report", "access.cache"] })], ...over });
const paged = (results: unknown[], next: string | null = null, count = results.length) => ({ count, next, previous: null, results });
const wrap = (node: React.ReactNode) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(["staff", "makerspaces"], [{ id: 1, timezone: "Asia/Kolkata" }]);
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
};
type Route = unknown | ((path: string) => unknown);
const respond = (routes: Record<string, Route>) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const hit = Object.entries(routes).find(([key]) => { const [method, start] = key.split(" "); return (init?.method ?? "GET") === method && path.startsWith(start); });
  const value = hit ? (typeof hit[1] === "function" ? hit[1](path) : hit[1]) : {};
  if (value instanceof Error) throw value;
  return value;
});
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => String(url).startsWith(path) && (init?.method ?? "GET") === method);
beforeEach(() => { staffRequest.mockReset(); respond({}); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("F13: pushing an adapter config", () => {
  const versions = [{ id: "c1", version: 1, config: { poll_seconds: 5 }, created_at: now, ack_outcome: "applied", ack_detail: "", acked_at: now },
    { id: "c2", version: 2, config: { poll_seconds: 10 }, created_at: now, ack_outcome: "", ack_detail: "", acked_at: null }];

  it("starts from the config in use and cannot push it unchanged", async () => {
    respond({ "GET /admin/adapters/a1/config-versions": versions });
    wrap(<AdapterOfflineConfig makerspaceId={1} adapter={adapter()} />);
    const box = await screen.findByLabelText(/New config/);
    expect(JSON.parse((box as HTMLTextAreaElement).value)).toEqual({ poll_seconds: 10 });
    expect(screen.getByRole("button", { name: "Push new version" })).toBeDisabled();
  });

  it("offers no push at all when the current config could not be loaded", async () => {
    respond({ "GET /admin/adapters/a1/config-versions": down() });
    wrap(<AdapterOfflineConfig makerspaceId={1} adapter={adapter()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
    expect(screen.queryByRole("button", { name: "Push new version" })).toBeNull();
  });
});

describe("F19: a list that failed is not an empty list", () => {
  it.each([
    ["log bundles", "/admin/adapter-bindings/b1/artifacts", <AdapterDiagnostics makerspaceId={1} adapter={adapter()} bundles />, /Nothing uploaded yet/],
    ["artifacts", "/admin/adapter-bindings/b1/artifacts", <AdapterArtifacts makerspaceId={1} adapter={adapter()} />, /Nothing uploaded yet/],
    ["detections", "/admin/adapter-bindings/b1/detections", <AdapterDetections makerspaceId={1} adapter={adapter()} />, /No detections/],
    ["credentials", "/admin/makerspace/1/adapter-credentials", <AdapterCredentials makerspaceId={1} />, /No credentials yet/],
  ])("%s: an alert and no empty message, then Try again", async (_name, path, node, empty) => {
    staffRequest.mockImplementation(() => new Promise(() => undefined));
    const loading = wrap(node);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByText(empty)).toBeNull();
    loading.unmount();
    respond({ [`GET ${path}`]: down() });
    wrap(node);
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
    expect(screen.queryByText(empty)).toBeNull();
    respond({ [`GET ${path}`]: paged([]) });
    fireEvent.click(screen.getByRole("button", { name: /Try again|Retry/ }));
    expect(await screen.findByText(empty)).toBeVisible();
  });

  it("does not offer to create a webhook when the existing one could not be read", async () => {
    respond({ "GET /admin/adapters/a1/webhook": down() });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
    expect(screen.queryByRole("button", { name: "Create webhook" })).toBeNull();
  });

  it("says when only the newest 50 commands are listed", async () => {
    respond({ "GET /admin/adapters/a1/commands": Array.from({ length: 50 }, (_, index) => ({ id: `k${index}`, binding: "b1", capability: "control", command: "pause", status: "succeeded", created_at: now, error: "", attempts: 1 })) });
    wrap(<AdapterLogs makerspaceId={1} adapter={adapter()} />);
    expect(await screen.findByText(/Only the latest 50 are listed/)).toBeVisible();
  });
});

describe("F25: turning a webhook off asks in a dialog", () => {
  const hook = { url: "https://hooks.example/x", enabled: true, include_data: false, secret_version: 1, consecutive_failures: 0, disabled_at: null, disabled_reason: "", last_success_at: null };
  it("sends nothing until it is confirmed", async () => {
    respond({ "GET /admin/adapters/a1/webhook/deliveries": { results: [] }, "GET /admin/adapters/a1/webhook": hook, "DELETE /admin/adapters/a1/webhook": down() });
    wrap(<AdapterWebhook makerspaceId={1} adapterId="a1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));
    expect(sent("DELETE", "/admin/adapters/a1/webhook")).toHaveLength(0);
    const dialog = screen.getByRole("dialog", { name: "Turn off this webhook?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Turn off" }));
    expect(await within(dialog).findByText(/Try later/)).toBeVisible();
  });
});

describe("F11: finding a member for a credential", () => {
  it("says it found nobody, and says when there are more than fit", async () => {
    respond({ "GET /admin/makerspace/1/adapter-credentials": paged([]),
      "GET /admin/memberships": (path: string) => path.includes("q=zz") ? paged([]) : paged([{ id: 1, user: { id: 9, display_name: "Asha Rao", username: "asha" } }], null, 40) });
    wrap(<AdapterCredentials makerspaceId={1} />);
    fireEvent.change(await screen.findByLabelText("Member"), { target: { value: "zz" } });
    expect(await screen.findByText("No member matches zz.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Member"), { target: { value: "as" } });
    expect(await screen.findByRole("button", { name: /Asha Rao/ })).toBeVisible();
    expect(screen.getByText("Refine your search to find more members.")).toBeVisible();
  });

  it("shows a failed search instead of silence", async () => {
    respond({ "GET /admin/makerspace/1/adapter-credentials": paged([]), "GET /admin/memberships": down() });
    wrap(<AdapterCredentials makerspaceId={1} />);
    fireEvent.change(await screen.findByLabelText("Member"), { target: { value: "as" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
  });
});

describe("F14 and F22: the access log", () => {
  it("turns a date into the space's own day", () => {
    expect(dayStart("2026-12-10", "Asia/Kolkata")).toBe("2026-12-09T18:30:00Z");
    expect(dayEnd("2026-12-10", "Asia/Kolkata")).toBe("2026-12-10T18:29:59.999Z");
    expect(dayStart("2026-12-10", "UTC")).toBe("2026-12-10T00:00:00Z");
  });

  it("asks for that day, filters by a named reason and shows plain words", async () => {
    respond({ "GET /admin/adapters/a1/access-decisions": paged([{ id: "x", binding: "b1", member: 9, credential_type: "nfc", allowed: false, reason: "presence_required", session_id: null, created_at: now }]) });
    wrap(<AccessLog makerspaceId={1} adapter={adapter()} nameOf={() => "Front door"} />);
    expect(await screen.findByText("Not checked in", { selector: ":not(option)" })).toBeVisible();
    expect(screen.queryByText(/presence required/)).toBeNull();
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-12-10" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "locked_out" } });
    await waitFor(() => { const last = decodeURIComponent(String(staffRequest.mock.calls.at(-1)?.[0])); expect(last).toContain("since=2026-12-09T18:30:00Z"); expect(last).toContain("reason=locked_out"); });
  });

  it("names adapter kinds and reasons, and keeps an unknown code readable", () => {
    expect(adapterKindLabel("fdm_printer")).toBe("Filament 3D printer");
    expect(adapterKindLabel("new_kind")).toBe("new kind");
    expect(accessReasonLabel("out_of_order")).toBe("Out of order");
    // The rule asks for the current version: an accepted older one is refused too.
    expect(accessReasonLabel("waiver_acceptance_required")).toBe("Current waiver not accepted yet");
    expect(accessReasonLabel("some_code")).toBe("some code");
  });
});

describe("F18: adapter jobs", () => {
  it("goes back a page when the last one is gone", async () => {
    const job = { id: "j1", service_request_id: 5, service_request_name: "Bracket", machine_name: "Prusa", state: "applied", telemetry_state: "", progress_percent: null, outcome: "completed", actual_minutes: 3,
      percent_complete: null, failure_reason: "", reported_at: now, applied_at: now, created_at: now, command_status: "succeeded", command_attempts: 1, command_error: "" };
    respond({ "GET /admin/adapter-bindings/b1/jobs": (path: string) => path.includes("page=2") ? new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" }) : paged([job], "next", 25) });
    wrap(<AdapterJobs makerspaceId={1} adapterId="a1" name="Prusa" binding={binding()} disabled={false} />);
    fireEvent.click(screen.getByText("Jobs"));
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(sent("GET", "/admin/adapter-bindings/b1/jobs?page=1").length).toBeGreaterThan(0));
    await waitFor(() => expect(sent("GET", "/admin/adapter-bindings/b1/jobs?page=2")).toHaveLength(1));
    expect(await screen.findByText(/Bracket/)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("shelf pointer", () => {
  const pointer = binding({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", capabilities: ["locate.indicate", "locate.calibrate"] });
  const pose = (id: string, target: string) => ({ id, binding: "b2", target_type: "storage_location", target_id: target, pose: { pan: 1, tilt: 2 }, note: "", saved_by: 1, updated_at: now });
  const inventory = paged([{ id: 1, name: "Drill", storage_location: "Shelf B2" }, { id: 2, name: "Saw", storage_location: "Shelf C1" }]);

  it("F16: never says it is pointing when the server refused, and offers another try", async () => {
    respond({ "GET /admin/adapter-bindings/b2/poses": [pose("p1", "Shelf B2")], "GET /admin/makerspace/1/inventory": inventory,
      "POST /admin/adapter-bindings/b2/indicate": new StructuredApiError(409, { detail: "x", code: "adapter_unavailable" }) });
    wrap(<ShelfWalk makerspaceId={1} adapterId="a1" binding={pointer} />);
    await waitFor(() => expect(sent("GET", "/admin/adapter-bindings/b2/poses")).toHaveLength(1));
    fireEvent.click(await screen.findByRole("button", { name: "Walk the shelves" }));
    expect(await screen.findByText(/The adapter is offline right now/)).toBeVisible();
    expect(screen.queryByText("Sent")).toBeNull();
    respond({ "GET /admin/adapter-bindings/b2/poses": [pose("p1", "Shelf B2")], "GET /admin/makerspace/1/inventory": inventory });
    fireEvent.click(screen.getByRole("button", { name: "Point again" }));
    expect(await screen.findByText("Sent")).toBeVisible();
  });

  it("F16: Stop still reaches the lit shelf after the target was changed", async () => {
    respond({ "GET /admin/makerspace/1/inventory": inventory });
    wrap(<ShelfIndicate makerspaceId={1} adapterId="a1" binding={pointer} />);
    const target = await screen.findByLabelText("Storage location");
    await waitFor(() => expect(target).toHaveTextContent("Shelf B2"));
    fireEvent.change(target, { target: { value: "Shelf B2" } });
    fireEvent.click(screen.getByRole("button", { name: "Indicate" }));
    await screen.findByText("Sent to the pointer.");
    fireEvent.change(target, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Stop pointing" }));
    await waitFor(() => expect(sent("POST", "/admin/adapter-bindings/b2/indicate")).toHaveLength(2));
    expect(JSON.parse(sent("POST", "/admin/adapter-bindings/b2/indicate")[1][1].body)).toEqual({ mode: "clear", target_type: "storage_location", target_id: "Shelf B2" });
  });

  it("S3: numbers being typed are not overwritten by the reported position", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let pan = 10;
    respond({ "GET /admin/adapter-bindings/b2/position": () => ({ pose: { pan, tilt: 5 } }), "GET /admin/makerspace/1/inventory": inventory, "GET /admin/adapter-bindings/b2/poses": [] });
    wrap(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={pointer} />);
    const box = await screen.findByDisplayValue("10");
    fireEvent.change(box, { target: { value: "42" } });
    pan = 11;
    await act(async () => { await vi.advanceTimersByTimeAsync(7_000); });
    expect(await screen.findByText(/pan 11/)).toBeVisible();
    expect(screen.getByDisplayValue("42")).toBe(box);
  });

  it("F25: clearing a position asks in a dialog", async () => {
    respond({ "GET /admin/adapter-bindings/b2/poses": [pose("p1", "Shelf B2")], "GET /admin/makerspace/1/inventory": inventory });
    wrap(<ShelfCalibrate makerspaceId={1} adapterId="a1" binding={pointer} />);
    fireEvent.click(await screen.findByRole("button", { name: /^Clear Shelf B2/ }));
    const dialog = screen.getByRole("dialog", { name: /Clear the position of Shelf B2/ });
    expect(sent("DELETE", "/admin/adapter-bindings/b2/poses")).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear position" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(true));
  });

  it("F28: Saved goes away when a limit is changed again", async () => {
    wrap(<ShelfPointerLimits makerspaceId={1} binding={{ ...pointer, config: { max_on_seconds: 20 } }} />);
    const [box] = screen.getAllByRole("textbox").concat(screen.queryAllByRole("spinbutton"));
    fireEvent.change(box, { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByText(/Saved/)).toBeVisible();
    fireEvent.change(box, { target: { value: "12" } });
    await waitFor(() => expect(screen.queryByText(/Saved\b/)).toBeNull());
  });
});

describe("F17: the camera view survives a missed picture", () => {
  const picture = { content_type: "image/jpeg", data: "QUJD" };
  const transport = (frame: WatchTransport["frame"]): WatchTransport => ({ poll: vi.fn(async () => ({ signals: [], ice_servers: [] })), signal: vi.fn(async () => ({ n: 1 })), frame });

  it("asks again after a failed frame, and ends only when the server says so", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubGlobal("RTCPeerConnection", undefined);
    const frame = vi.fn().mockRejectedValueOnce(new Error("network")).mockResolvedValueOnce(picture).mockRejectedValue(new StructuredApiError(409, { detail: "over", code: "watch_ended" }));
    render(<WatchViewer transport={transport(frame)} label="Camera view" />);
    await waitFor(() => expect(frame).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("This watch has ended.")).toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(5_100); });
    expect(await screen.findByRole("img", { name: "Camera view" })).toBeVisible();
    await act(async () => { await vi.advanceTimersByTimeAsync(5_100); });
    expect(await screen.findByText("This watch has ended.")).toBeVisible();
  });
});
