import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { AdapterCredentials } from "./AdapterCredentials";
import { AdapterDiagnostics } from "./AdapterDiagnostics";
import { AdapterEnroll } from "./AdapterEnroll";
import { AdapterJobs } from "./AdapterJobs";
import { AdapterTypeProfiles } from "./AdapterTypeProfiles";
import type { AdapterSummary, Binding } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const now = new Date().toISOString();
const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b1", target_type: "machine", machine_id: 7, target_id: "", external_ref: "", capabilities: ["status", "control"], enabled: true, status: null, ...over });
const adapter = (over: Partial<AdapterSummary> = {}): AdapterSummary => ({ online: true, offline_since: null, id: "a1", name: "Bridge", status: "active", last_seen_at: null, adapter_kind: "x", vendor: "", software_version: "",
  capabilities: [], config_version: 1, hello_at: null, bindings: [binding({ capabilities: ["diagnostics"] })], ...over });
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const respond = (overrides: Record<string, unknown> = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${path.split("?")[0]}`;
  if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
  if (path.includes("adapter-profile")) return { machine_type_id: 3, config: {}, updated_at: null };
  if (path.includes("machine-service/board")) return { lanes: [{ machine_id: 7, running: [{ id: 5, title: "Bracket" }] }] };
  if (path.includes("machine-types")) return { results: [{ id: 3, name: "FDM printer" }] };
  if (path.includes("/machines")) return { results: [{ id: 7, name: "Prusa", is_active: true, machine_type: { id: 3 } }] };
  if (path.includes("/jobs")) return { count: 0, next: null, previous: null, results: [] };
  if (path.includes("/adapter-credentials")) return { count: 0, next: null, previous: null, results: [] };
  if (path.includes("/artifacts")) return { results: [] };
  return {};
});
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => url === path && (init?.method ?? "GET") === method);
const credential = (over: Record<string, unknown>) => ({ id: "c", user: 9, user_name: "Asha", kind: "nfc", label: "", locked_until: null, last_used_at: null, disabled_at: null, created_at: now, ...over });

const paged = (results: unknown[], next: string | null = null) => ({ count: results.length, next, previous: null, results });

describe("AdapterCredentials states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("tells active, locked and disabled credentials apart and offers disabling only on the living ones", async () => {
    respond({ "GET /admin/makerspace/1/adapter-credentials": paged([credential({ id: "c1" }), credential({ id: "c2", user_name: "", kind: "pin", locked_until: new Date(Date.now() + 3_600_000).toISOString() }),
      credential({ id: "c3", disabled_at: now })]) });
    wrap(<AdapterCredentials makerspaceId={1} />);
    const list = await screen.findByRole("list", { name: "Credentials" });
    expect(within(list).getByText("Active")).toBeVisible();
    expect(within(list).getByText("Locked after wrong tries")).toBeVisible();
    expect(within(list).getByText("Disabled")).toBeVisible();
    expect(within(list).getByText("Member #9")).toBeVisible();
    expect(within(list).getAllByRole("button", { name: /^Disable/ })).toHaveLength(2);
  });

  it("disables a credential after a confirmation and shows a refusal beside it", async () => {
    respond({ "GET /admin/makerspace/1/adapter-credentials": paged([credential({ id: "c1" })]), "DELETE /admin/adapter-credentials/c1": new StructuredApiError(404, { detail: "Gone already." }) });
    wrap(<AdapterCredentials makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Disable NFC tag for Asha" }));
    expect(sent("DELETE", "/admin/adapter-credentials/c1")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    expect(await screen.findByText("Gone already.")).toBeVisible();
  });

  it("explains a PIN that is too easy to guess and keeps what was typed", async () => {
    respond({ "GET /admin/memberships": { results: [{ id: 1, user: { id: 9, display_name: "Asha Rao", username: "asha" } }] },
      "POST /admin/makerspace/1/adapter-credentials": new StructuredApiError(400, { detail: "x", code: "weak_pin" }) });
    wrap(<AdapterCredentials makerspaceId={1} />);
    fireEvent.change(await screen.findByLabelText("Member"), { target: { value: "As" } });
    fireEvent.click(await screen.findByRole("button", { name: /Asha Rao/ }));
    fireEvent.change(screen.getByLabelText("Kind"), { target: { value: "pin" } });
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Add credential" }));
    expect(await screen.findByText("That PIN is too easy to guess. Choose another.")).toBeVisible();
    expect(screen.getByLabelText("PIN")).toHaveValue("123456");
  });

  it("pages through the credentials", async () => {
    respond({ "GET /admin/makerspace/1/adapter-credentials": paged([credential({ id: "c1" })], "next") });
    wrap(<AdapterCredentials makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(sent("GET", "/admin/makerspace/1/adapter-credentials?page=2")).toHaveLength(1));
  });

  it("says there are none yet when the space has no credentials", async () => {
    wrap(<AdapterCredentials makerspaceId={1} />);
    expect(await screen.findByText("No credentials yet.")).toBeVisible();
  });
});

describe("AdapterEnroll states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("keeps Enrol bridge disabled until the bridge has a name, and Cancel never calls the server", () => {
    const onClose = vi.fn();
    wrap(<AdapterEnroll makerspaceId={1} onClose={onClose} />);
    expect(screen.getByRole("button", { name: "Enrol bridge" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Bridge name"), { target: { value: "  " } });
    expect(screen.getByRole("button", { name: "Enrol bridge" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalled();
    expect(staffRequest).not.toHaveBeenCalled();
  });
});

describe("AdapterJobs states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });
  const open = async (props: { disabled?: boolean } = {}) => { wrap(<AdapterJobs makerspaceId={1} adapterId="a1" name="Prusa" binding={binding()} disabled={props.disabled ?? false} />); fireEvent.click(screen.getByText("Jobs")); };

  it("says no jobs match and keeps Send disabled until a running job is chosen", async () => {
    await open();
    expect(await screen.findByText("No jobs match.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Send to adapter" })).toBeDisabled();
  });

  it("explains an offline adapter when sending a running job is refused", async () => {
    respond({ "POST /admin/adapter-bindings/b1/jobs": new StructuredApiError(409, { detail: "x", code: "adapter_unavailable" }) });
    await open();
    await waitFor(() => expect(screen.getByLabelText("Running job")).toHaveTextContent("Bracket"));
    fireEvent.change(screen.getByLabelText("Running job"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Send to adapter" }));
    expect(await screen.findByText("The adapter is offline right now, so the command was not sent.")).toBeVisible();
  });

  it("offers review and apply for a job that needs review and shows the adapter's error with it", async () => {
    const job = { id: "j1", service_request_id: 5, service_request_name: "Bracket v2", machine_name: "Prusa", state: "needs_review", telemetry_state: "", progress_percent: null, outcome: "failed",
      actual_minutes: null, percent_complete: null, failure_reason: "Nozzle clogged", reported_at: now, applied_at: null, created_at: now, command_status: "failed", command_attempts: 2, command_error: "E42" };
    respond({ "GET /admin/adapter-bindings/b1/jobs": { count: 1, next: null, previous: null, results: [job] } });
    await open();
    expect(await screen.findByRole("button", { name: "Review and apply" })).toBeVisible();
    expect(screen.getByText(/Adapter error: E42/)).toBeVisible();
    expect(screen.getByText(/Nozzle clogged/)).toBeVisible();
  });

  const waiting = { id: "j2", service_request_id: 5, service_request_name: "Bracket", machine_name: "Prusa", state: "awaiting", telemetry_state: "", progress_percent: null, outcome: null,
    actual_minutes: null, percent_complete: null, failure_reason: "", reported_at: null, applied_at: null, created_at: now, command_status: "queued", command_attempts: 0, command_error: "" };

  it("calls one waiting job back after a question (screens-02b-r5 F1)", async () => {
    respond({ "GET /admin/adapter-bindings/b1/jobs": { count: 1, next: null, previous: null, results: [waiting] } });
    await open();
    fireEvent.click(await screen.findByRole("button", { name: "Cancel job" }));
    expect(sent("POST", "/admin/adapter-bindings/b1/commands")).toHaveLength(0);
    fireEvent.click(within(screen.getByRole("dialog", { name: "Cancel Bracket?" })).getByRole("button", { name: "Cancel job" }));
    expect(await screen.findByText("The adapter was told to cancel Bracket.")).toBeVisible();
    const [[, init]] = sent("POST", "/admin/adapter-bindings/b1/commands");
    expect(JSON.parse(init.body)).toEqual({ capability: "job.dispatch", command: "cancel_job", params: { job_id: "j2" } });
  });

  it("says why a job was called back, and offers no cancel for it", async () => {
    respond({ "GET /admin/adapter-bindings/b1/jobs": { count: 1, next: null, previous: null, results: [{ ...waiting, state: "cancelled", command_status: "cancelled", command_error: "superseded" }] } });
    await open();
    expect(await screen.findByText(/Called back before the adapter confirmed it\./)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancel job" })).toBeNull();
  });

  it("disables sending on a revoked adapter", async () => {
    await open({ disabled: true });
    expect(await screen.findByLabelText("Running job")).toBeDisabled();
  });
});

describe("AdapterTypeProfiles states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("says there are no machine types yet", async () => {
    respond({ "GET /admin/makerspace/1/machine-types": { results: [] }, "GET /admin/makerspaces/1/machine-types": { results: [] } });
    wrap(<AdapterTypeProfiles makerspaceId={1} />);
    expect(await screen.findByText("No machine types yet.")).toBeVisible();
  });

  it("rejects a minutes value out of range and sends nothing", async () => {
    wrap(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("FDM printer"));
    fireEvent.change(await screen.findByLabelText("Longest session (minutes)"), { target: { value: "5000" } });
    expect(screen.getByText("Use a whole number from 1 to 1440.")).toBeVisible();
    fireEvent.submit(screen.getByRole("form", { name: "Safety defaults for FDM printer" }));
    expect(sent("PUT", "/admin/makerspace/1/machine-types/3/adapter-profile")).toHaveLength(0);
  });

  it("keeps safety defaults read-only when the existing profile could not be loaded", async () => {
    const path = "/admin/makerspace/1/machine-types/3/adapter-profile";
    const failure = new StructuredApiError(503, { detail: "Safety defaults unavailable.", code: "unavailable" });
    respond({ [`GET ${path}`]: failure });
    wrap(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("FDM printer"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Safety defaults unavailable.");
    expect(failure).toMatchObject({ status: 503, code: "unavailable" });
    expect(screen.queryByRole("button", { name: "Save defaults" })).toBeNull();
    expect(sent("PUT", path)).toHaveLength(0);
  });

  it("shows a refused save in the form", async () => {
    respond({ "PUT /admin/makerspace/1/machine-types/3/adapter-profile": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    wrap(<AdapterTypeProfiles makerspaceId={1} />);
    fireEvent.click(await screen.findByText("FDM printer"));
    fireEvent.click(await screen.findByRole("button", { name: "Save defaults" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This adapter has been revoked");
  });
});

describe("AdapterDiagnostics states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond(); });

  it("says no target reports diagnostics when none of the bindings does", async () => {
    wrap(<AdapterDiagnostics makerspaceId={1} adapter={adapter({ bindings: [binding()] })} bundles />);
    expect(await screen.findByText("No target on this adapter reports diagnostics.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Ask/ })).toBeNull();
  });

  it("confirms a requested bundle, and explains a refusal from an offline adapter", async () => {
    respond({ "POST /admin/adapter-bindings/b1/log-bundle": { command_id: "c", status: "queued" } });
    const { unmount } = wrap(<AdapterDiagnostics makerspaceId={1} adapter={adapter()} bundles />);
    fireEvent.click(await screen.findByRole("button", { name: "Request log bundle" }));
    expect(await screen.findByText("Requested. It appears below when the adapter uploads it.")).toBeVisible();
    unmount();
    respond({ "POST /admin/adapter-bindings/b1/log-bundle": new StructuredApiError(409, { detail: "x", code: "adapter_unavailable" }) });
    wrap(<AdapterDiagnostics makerspaceId={1} adapter={adapter()} bundles />);
    fireEvent.click(await screen.findByRole("button", { name: "Request log bundle" }));
    expect(await screen.findByText("The adapter is offline right now, so the command was not sent.")).toBeVisible();
  });

  it("will not ask for a bundle while the artifacts switch is off", async () => {
    wrap(<AdapterDiagnostics makerspaceId={1} adapter={adapter()} bundles={false} />);
    expect(await screen.findByRole("button", { name: "Request log bundle" })).toBeDisabled();
  });
});
