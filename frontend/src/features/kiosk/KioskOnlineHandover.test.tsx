import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { NetworkError, StructuredApiError } from "../../lib/api/errors";
import { KioskOnlineHandover } from "./KioskOnlineHandover";
import * as api from "./kioskApi";

vi.mock("./kioskApi", async original => ({ ...await original<typeof import("./kioskApi")>(), loadWorkPackage: vi.fn(), prepareEvidence: vi.fn(), runOnlineCommand: vi.fn() }));
const evidenceProps = vi.hoisted(() => vi.fn());
vi.mock("../staff/panels/EvidenceUpload", () => ({ EvidenceUpload: (props: { onUploaded: (id: number) => void; initialFile?: File | null }) => {
  evidenceProps(props);
  return <button type="button" onClick={() => props.onUploaded(7)}>Upload photo</button>;
} }));

describe("kept offline photo (persona-fx-lending-r2 F2)", () => {
  it("hands the in-memory photo to the photo step of the request loaded next", async () => {
    vi.mocked(api.loadWorkPackage).mockResolvedValue({ kind: "reviewed_request", id: 4, status: "issued",
      display_label: "Request #4", person_display: "Member", box: "Tool box",
      lines: [{ item_id: 5, label: "Driver", quantity: 1, returned: 0 }], return_resolutions: ["returned"],
      expires_at: "2999-01-01T00:00:00Z", command_age_limit_seconds: 3600, evidence_max_bytes: 10000 });
    const photo = new File(["bytes"], "handover-1.jpg", { type: "image/jpeg" });
    render(<KioskOnlineHandover token="desk" makerspaceId={1} initialPhoto={photo} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["reviewed_return"] }} />);
    expect(screen.getByText("The saved photo will be used for the request you load.")).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox", { name: "Request number" }), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    await screen.findByRole("button", { name: "Upload photo" });
    expect(evidenceProps).toHaveBeenLastCalledWith(expect.objectContaining({ initialFile: photo, evidenceType: "return" }));
  });
});

describe("kiosk kit capture", () => {
  it("keeps the issue blocked until counted and forwards physical counts with evidence", async () => {
    vi.mocked(api.loadWorkPackage).mockResolvedValue({ kind: "reviewed_request", id: 4,
      status: "accepted", display_label: "Request #4", person_display: "Member", box: "Tool box",
      lines: [{ item_id: 5, label: "Driver", quantity: 1, returned: 0 }],
      kit_components: [{ key: "bits", label: "Bits", owner_label: "Driver", quantity: 12 }],
      return_resolutions: ["returned"], expires_at: "2999-01-01T00:00:00Z",
      command_age_limit_seconds: 3600, evidence_max_bytes: 10000 });
    vi.mocked(api.runOnlineCommand).mockResolvedValue({ kind: "reviewed_issue", result: {} });
    render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["reviewed_issue"] }} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Request number" }), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    fireEvent.click(await screen.findByRole("button", { name: "Upload photo" }));
    // Blocked with a visible reason: focusable, aria-disabled, and a click sends nothing.
    const issue = screen.getByRole("button", { name: "Issue items" });
    expect(issue).toHaveAttribute("aria-disabled", "true");
    expect(issue).toHaveAccessibleDescription("Check every kit part to continue.");
    // The reason is shown once: the form's own hint does not repeat it.
    expect(screen.getAllByText("Check every kit part to continue.")).toHaveLength(1);
    fireEvent.click(issue);
    expect(api.runOnlineCommand).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "11" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Issue items" })).not.toHaveAttribute("aria-disabled"));
    expect(screen.getByRole("button", { name: "Issue items" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Issue items" }));
    await waitFor(() => expect(api.runOnlineCommand).toHaveBeenCalledWith("desk", "lease", "reviewed_issue",
      expect.objectContaining({ request_id: 4, evidence_id: 7, kit_checklist: [{ key: "bits", present: 11 }] })));
  });

  it.each([
    [409, "lease_expired", "Unlock the station again to continue."],
    [400, "box_validation_error", "Check that the box belongs to this request and is available."],
    [409, "invalid_transition", "The request changed. Load it again before continuing."],
  ])("shows the recovery action for %s %s", async (status, code, message) => {
    vi.mocked(api.loadWorkPackage).mockResolvedValue({ kind: "reviewed_request", id: 4, status: "accepted",
      display_label: "Request #4", person_display: "Member", box: null, lines: [], return_resolutions: [],
      expires_at: "2999-01-01T00:00:00Z", command_age_limit_seconds: 3600, evidence_max_bytes: 10000 });
    vi.mocked(api.runOnlineCommand).mockRejectedValueOnce(new StructuredApiError(status, { code, detail: "Command refused." }));
    render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["assign_box"] }} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Request number" }), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    fireEvent.change(await screen.findByRole("textbox", { name: "Box code" }), { target: { value: "BOX9" } });
    fireEvent.click(screen.getByRole("button", { name: "Assign box" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("keeps cancellation blocked while a new work package is loading", async () => {
    const first: api.KioskWorkPackage = { kind: "reviewed_request", id: 4, status: "accepted", display_label: "Request #4",
      person_display: "Member", box: null, lines: [], return_resolutions: [], expires_at: "2999-01-01T00:00:00Z",
      command_age_limit_seconds: 3600, evidence_max_bytes: 10000 };
    let resolveLoad!: (work: api.KioskWorkPackage) => void;
    vi.mocked(api.loadWorkPackage).mockResolvedValueOnce(first)
      .mockReturnValueOnce(new Promise(resolve => { resolveLoad = resolve; }));
    render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["assign_box"] }} />);
    const request = screen.getByRole("textbox", { name: "Request number" });
    fireEvent.change(request, { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    expect(await screen.findByRole("button", { name: "Cancel" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Cancel" })).not.toHaveAttribute("aria-disabled");
    fireEvent.change(request, { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("heading", { name: "Request #4" })).toBeVisible();
    resolveLoad({ ...first, id: 8, display_label: "Request #8" });
    expect(await screen.findByRole("heading", { name: "Request #8" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Cancel" })).not.toHaveAttribute("aria-disabled");
  });
});

describe("a return whose answer was lost (screens-09-r2 F2, decision 2243)", () => {
  const issued = (returned: number): api.KioskWorkPackage => ({ kind: "reviewed_request", id: 4, status: returned ? "partially_returned" : "issued",
    display_label: "Request #4", person_display: "Member", box: "Tool box", lines: [{ item_id: 5, label: "Clamp", quantity: 5, returned, requires_asset_qr: false }],
    return_resolutions: ["returned"], expires_at: "2999-01-01T00:00:00Z", command_age_limit_seconds: 3600, evidence_max_bytes: 10000 });
  const calls = () => vi.mocked(api.runOnlineCommand).mock.calls;
  async function returnTwo() {
    fireEvent.click(await screen.findByRole("button", { name: "Upload photo" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Scan the box" }), { target: { value: "BOX" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Remark" }), { target: { value: "ok" } });
    fireEvent.change(screen.getByRole("spinbutton", { name: /Clamp/ }), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Return items" }));
  }
  async function open() {
    vi.mocked(api.loadWorkPackage).mockReset().mockResolvedValue(issued(0));
    vi.mocked(api.runOnlineCommand).mockReset();
    render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["reviewed_return"] }} />);
    fireEvent.change(screen.getByRole("textbox", { name: "Request number" }), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
  }

  it.each([new NetworkError(), new StructuredApiError(502, {})])("blocks a second return until the server says what it recorded", async lost => {
    await open();
    vi.mocked(api.runOnlineCommand).mockRejectedValueOnce(lost).mockRejectedValueOnce(lost).mockResolvedValueOnce({ kind: "reviewed_return", result: {} });
    await returnTwo();
    expect(await screen.findByRole("alert")).toHaveTextContent("The answer from the server was lost.");
    expect(screen.queryByRole("button", { name: "Return items" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Check what was recorded/ }));
    await waitFor(() => expect(calls()).toHaveLength(2));
    vi.mocked(api.loadWorkPackage).mockResolvedValue(issued(2));
    const check = await screen.findByRole("button", { name: /Check what was recorded/ });
    fireEvent.click(check);
    expect(await screen.findByText("2 / 5 returned")).toBeVisible();
    expect(calls()).toHaveLength(3);
    expect(calls()[1]).toEqual(calls()[0]);
    expect(calls()[2]).toEqual(calls()[0]);
    expect(calls()[0][4]).toMatch(/^[0-9a-f-]{36}$/);
    expect(screen.getByRole("spinbutton", { name: /Clamp/ })).toHaveValue(null);
    // Two more that come back later are another return.
    vi.mocked(api.runOnlineCommand).mockResolvedValueOnce({ kind: "reviewed_return", result: {} });
    await returnTwo();
    await waitFor(() => expect(calls()).toHaveLength(4));
    expect(calls()[3][4]).not.toBe(calls()[0][4]);
  });

  it("keeps the same key when the request is loaded again, unchanged, and counted with a new photo", async () => {
    await open();
    vi.mocked(api.runOnlineCommand).mockRejectedValueOnce(new NetworkError()).mockResolvedValueOnce({ kind: "reviewed_return", result: {} });
    await returnTwo();
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    await screen.findByText("0 / 5 returned");
    await returnTwo();
    await waitFor(() => expect(calls()).toHaveLength(2));
    expect(calls()[1][4]).toBe(calls()[0][4]);
  });
});

describe("request number (line-web-04b-r5)", () => {
  it("refuses a request number that is not a whole number instead of cutting it to digits", async () => {
    vi.mocked(api.loadWorkPackage).mockReset();
    render(<KioskOnlineHandover token="desk" makerspaceId={1} lease={{ lease_token: "lease", lease_id: "id",
      expires_at: "2999-01-01T00:00:00Z", allowed_actions: [], permitted_operations: ["reviewed_issue"] }} />);
    const box = screen.getByRole("textbox", { name: "Request number" });
    fireEvent.change(box, { target: { value: "1.5" } });
    expect(box).toHaveValue("1.5");
    expect(box).toHaveAccessibleDescription("Enter a whole number.");
    expect(screen.getByRole("button", { name: "Load request" })).toBeDisabled();
    fireEvent.submit(box.closest("form")!);
    expect(api.loadWorkPackage).not.toHaveBeenCalled();
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.getByRole("button", { name: "Load request" })).toBeDisabled();
    fireEvent.change(box, { target: { value: " 15 " } });
    fireEvent.click(screen.getByRole("button", { name: "Load request" }));
    await waitFor(() => expect(api.loadWorkPackage).toHaveBeenCalledWith("desk", "lease", "reviewed_request", 15));
  });
});
