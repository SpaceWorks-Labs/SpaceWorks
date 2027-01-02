import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { DeviceIdentitySection } from "../DeviceIdentitySection";
import { HandoverCollectDialog } from "./HandoverCollectDialog";
import { MaintenanceFeedControl } from "./MaintenanceFeedControl";
import { PoolColourSelector } from "./PoolColourSelector";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../members/calendarFeeds/ownerScope", () => ({ OwnerScoped: ({ children }: { children: (scope: unknown) => React.ReactNode }) => children({ key: ["staff", "1"], admitted: () => true }) }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const serve = (overrides: Record<string, unknown> = {}, fallback: unknown = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${String(path).split("?")[0]}`;
  if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
  return fallback;
});
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => url === path && (init?.method ?? "GET") === method);

describe("DeviceIdentitySection states", () => {
  beforeEach(() => { staffRequest.mockReset(); serve(); });
  const device = (status: string) => ({ id: "d1", makerspace: 7, name: "Bench printer", kind: "printer", status, key_fingerprint: "abcdef0123456789", key_version: 1, last_seen_at: null,
    offline_since: null, offline_notified_at: null, offline_threshold_seconds: 300 }) as never;

  it("labels the enrollment button by device status and blocks revoking a device that is already revoked", () => {
    const labels: Record<string, string> = { pending: "Issue enrollment", active: "Rotate key", revoked: "Reactivate device" };
    for (const [status, label] of Object.entries(labels)) {
      const { unmount } = wrap(<DeviceIdentitySection device={device(status)} onGrant={vi.fn()} />);
      expect(screen.getByRole("button", { name: label })).toBeVisible();
      // A revoked device's Revoke is blocked with its reason: focusable (aria-disabled), and a click opens no confirmation.
      if (status === "revoked") for (const button of screen.getAllByRole("button", { name: /Revoke device/ })) {
        expect(button).toHaveAttribute("aria-disabled", "true");
        fireEvent.click(button);
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      }
      unmount();
    }
  });

  it("shows save actions only once the name changes, and shows a failed change as a retry line", async () => {
    serve({ "PATCH /admin/devices/d1": new StructuredApiError(500, { detail: "boom" }) });
    wrap(<DeviceIdentitySection device={device("active")} onGrant={vi.fn()} />);
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
    fireEvent.change(screen.getByDisplayValue("Bench printer"), { target: { value: "Bench printer 2" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
    expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
  });

  it("shows the permission reason without retrying a 403 refusal", async () => {
    const refusal = new StructuredApiError(403, { code: "permission_denied", detail: "This account cannot manage the device." });
    expect(refusal).toMatchObject({ status: 403, code: "permission_denied" });
    serve({ "PATCH /admin/devices/d1": refusal });
    wrap(<DeviceIdentitySection device={device("active")} onGrant={vi.fn()} />);
    fireEvent.change(screen.getByDisplayValue("Bench printer"), { target: { value: "Bench printer 2" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This account cannot manage the device.");
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("explains the quota refusal without opening an enrollment dialog", async () => {
    const failure = new StructuredApiError(409, { code: "devices_quota_reached", detail: "Limit reached." });
    serve({ "POST /admin/devices/d1/enrollments": failure });
    const onGrant = vi.fn();
    wrap(<DeviceIdentitySection device={device("revoked")} onGrant={onGrant} />);
    fireEvent.click(screen.getByRole("button", { name: "Reactivate device" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This space has reached its device limit.");
    expect(failure).toMatchObject({ status: 409, code: "devices_quota_reached" });
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(onGrant).not.toHaveBeenCalled();
  });

  it("hands the one-time enrollment to the caller without keeping it in the form", async () => {
    const grant = { enrollment_id: "g", device_id: "d1", purpose: "rotate", token: "tok", expires_at: "2026-12-01T00:00:00Z" };
    serve({ "POST /admin/devices/d1/enrollments": grant });
    const onGrant = vi.fn();
    wrap(<DeviceIdentitySection device={device("active")} onGrant={onGrant} />);
    fireEvent.click(screen.getByRole("button", { name: "Rotate key" }));
    await waitFor(() => expect(onGrant).toHaveBeenCalledWith(grant));
    expect(screen.queryByText("tok")).toBeNull();
  });
});

describe("HandoverCollectDialog states", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const job = { id: 5, title: "Drill mount", requester_name: "Ada", payment: null } as never;

  it("says the pickup code does not match when the desk typed the wrong one, and keeps the dialog open", async () => {
    serve({ "POST /admin/machine-service/requests/5/collect": new StructuredApiError(400, { detail: "x", code: "pickup_code" }) });
    const onDone = vi.fn();
    wrap(<HandoverCollectDialog job={job} makerspaceId={1} onDone={onDone} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole("textbox", { name: /Pickup code/ }), { target: { value: "0000" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Collected by/ }), { target: { value: "Sam" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark collected" }));
    expect(await screen.findByText("That pickup code does not match this job. Check it with the member and try again.")).toBeVisible();
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Mark collected" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Mark collected" })).not.toHaveAttribute("aria-disabled");
  });
});

describe("MaintenanceFeedControl states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("shows the private URL after creating or rotating, and clears it when the link is revoked", async () => {
    let enabled = false;
    staffRequest.mockImplementation(async (_path, init) => {
      if (init?.method === "POST") { enabled = true; return { feed_url: "https://x.example/feed/abc" }; }
      if (init?.method === "DELETE") { enabled = false; return undefined; }
      return { enabled };
    });
    wrap(<MaintenanceFeedControl makerspaceId={1} />);
    expect(screen.queryByLabelText("Private maintenance calendar URL")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Create calendar link" }));
    expect(await screen.findByLabelText("Private maintenance calendar URL")).toHaveValue("https://x.example/feed/abc");
    const revoke = await screen.findByRole("button", { name: "Revoke calendar link" });
    await waitFor(() => { expect(revoke).toBeEnabled(); expect(revoke).not.toHaveAttribute("aria-disabled"); });
    fireEvent.click(revoke);
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Revoke calendar link?" })).getByRole("button", { name: "Revoke link" }));
    await waitFor(() => expect(screen.queryByLabelText("Private maintenance calendar URL")).toBeNull());
    expect(sent("DELETE", "/admin/makerspaces/1/maintenance/feed")).toHaveLength(1);
  });

  it("shows a refused request as a message and never reveals a URL", async () => {
    serve({ "POST /admin/makerspaces/1/maintenance/feed": new StructuredApiError(403, { detail: "Feeds are switched off." }) });
    wrap(<MaintenanceFeedControl makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Create calendar link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Feeds are switched off.");
    expect(screen.queryByLabelText("Private maintenance calendar URL")).toBeNull();
  });
});

describe("PoolColourSelector states", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const type = { id: 3, name: "FDM", icon: "", capability_config: { metering_unit: "weight", requires_booking: false, accepted_colours: ["Red", "Blue"] } } as never;
  const mount = (props: Record<string, unknown> = {}) => {
    const onSelect = vi.fn();
    wrap(<PoolColourSelector makerspaceId={1} machineType={type} existingPools={[]} value="Red" valueHex="" onSelect={onSelect} {...props} />);
    return onSelect;
  };
  const admin = { "GET /auth/me": { is_superuser: false, makerspaces: [{ id: 1, can_configure_machine_types: true }] } };

  it("marks the chosen colour as pressed and passes the swatch hex when another is picked", () => {
    serve();
    const onSelect = mount();
    expect(screen.getByRole("button", { name: /Red/ })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: /Blue/ }));
    expect(onSelect).toHaveBeenCalledWith("Blue", "#2563eb");
  });

  it("falls back to a free-text colour when the type lists none", () => {
    serve();
    const onSelect = mount({ machineType: undefined });
    fireEvent.change(screen.getByPlaceholderText("e.g. Signal red"), { target: { value: "Signal red" } });
    expect(onSelect).toHaveBeenCalledWith("Signal red", "");
  });

  it("offers adding a colour only to someone allowed to configure machine types", async () => {
    serve({ "GET /auth/me": { is_superuser: false, makerspaces: [{ id: 1, can_configure_machine_types: false }] } });
    mount();
    await waitFor(() => expect(sent("GET", "/auth/me")).toHaveLength(1));
    expect(screen.queryByRole("button", { name: "Add a custom colour" })).toBeNull();
  });

  it("refuses a blank or duplicate custom colour before calling the server", async () => {
    serve(admin);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add a custom colour" }));
    fireEvent.click(screen.getByRole("button", { name: "Save custom colour" }));
    expect(screen.getByText("Colour name cannot be blank.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Custom colour name"), { target: { value: " red " } });
    fireEvent.click(screen.getByRole("button", { name: "Save custom colour" }));
    expect(screen.getByText("Colour name already exists.")).toBeVisible();
    expect(sent("PATCH", "/admin/makerspace/1/machine-types/3").length + sent("PUT", "/admin/makerspace/1/machine-types/3").length).toBe(0);
  });

  it("saves a new colour onto the type, selects it, and shows a refused save", async () => {
    serve({ ...admin, "PATCH /admin/makerspace/1/machine-types/3": {}, "PUT /admin/makerspace/1/machine-types/3": {} });
    const onSelect = mount();
    fireEvent.click(await screen.findByRole("button", { name: "Add a custom colour" }));
    fireEvent.change(screen.getByLabelText("Custom colour name"), { target: { value: "Teal" } });
    fireEvent.click(screen.getByRole("button", { name: "Save custom colour" }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("Teal", "#000000"));
    serve({ ...admin, "PATCH /admin/makerspace/1/machine-types/3": new StructuredApiError(409, { detail: "Type is built in." }), "PUT /admin/makerspace/1/machine-types/3": new StructuredApiError(409, { detail: "Type is built in." }) });
    fireEvent.click(await screen.findByRole("button", { name: "Add a custom colour" }));
    fireEvent.change(screen.getByLabelText("Custom colour name"), { target: { value: "Pink2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save custom colour" }));
    expect(await screen.findByText("Type is built in.")).toBeVisible();
  });
});
