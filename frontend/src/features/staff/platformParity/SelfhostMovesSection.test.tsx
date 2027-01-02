import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { SelfhostMovesSection } from "./SelfhostMovesSection";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const pii = vi.hoisted(() => ({ getPiiAccess: vi.fn(), openPiiAccess: vi.fn() }));
vi.mock("../../../lib/api/piiAccess", async importOriginal => ({ ...(await importOriginal<object>()), ...pii }));

const base = { makerspace: 1, note: "", requested_at: "2026-11-01T10:00:00Z", decided_at: null, decision_note: "",
  recipient_fingerprint: "", exported_at: null, artifact_sha256: "", failure_code: "", has_file: false };
const moves = [
  { ...base, id: "a1", makerspace_name: "North Lab", status: "requested", status_label: "Requested" },
  { ...base, id: "b2", makerspace_name: "South Lab", status: "approved", status_label: "Approved" },
  { ...base, id: "c3", makerspace_name: "East Lab", status: "exported", status_label: "Exported", has_file: true },
];
const AGE = "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p";

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><SelfhostMovesSection /></QueryClientProvider>);
}

describe("SelfhostMovesSection", () => {
  beforeEach(() => {
    request.mockReset();
    pii.getPiiAccess.mockReset().mockResolvedValue({ makerspace_id: 1, viewer_is_superadmin: true, pii_visible: true, active: null, space_grants: [], recent: [] });
    request.mockImplementation(async (_path, init) => (init?.method ? moves[1] : { count: 3, next: null, previous: null, results: moves }) as never);
  });

  it("keeps visible retry and delete actions in their accessible names", async () => {
    const failed = { ...base, id: "d4", makerspace_name: "West Lab", status: "failed", status_label: "Failed", has_file: true };
    request.mockResolvedValue({ count: 1, next: null, previous: null, results: [failed] } as never);
    renderSection();
    expect(await screen.findByText("Export again…", { selector: "button", exact: true })).toHaveAccessibleName(/^Export again… West Lab$/);
    expect(screen.getByText("Delete file…", { selector: "button", exact: true })).toHaveAccessibleName(/^Delete file… West Lab$/);
  });

  it("explains the interrupted-export and platform-key failure codes instead of showing them raw", async () => {
    const labels = {
      export_interrupted: "The export was interrupted. Export again.",
      platform_key_retired: "This server still uses a platform key that was replaced.",
      platform_key_missing: "This server has no platform key.",
      pii_access_required: "Personal data access closed before the export began. Open it and export again.",
      closure_changed: "The people in the space changed while the export began. Export again.",
      actor_missing: "The account that started the export no longer exists. Export again.",
    };
    const failed = Object.keys(labels).map((code, index) => ({
      ...base, id: `f${index}`, makerspace_name: `Lab ${index}`, status: "failed", status_label: "Failed", failure_code: code }));
    request.mockResolvedValue({ count: failed.length, next: null, previous: null, results: failed } as never);
    const { container } = renderSection();
    for (const label of Object.values(labels)) expect(await screen.findByText(label, { exact: false })).toBeInTheDocument();
    for (const code of Object.keys(labels)) expect(container).not.toHaveTextContent(code);
  });

  it("says what to do after a failure it does not know, with the code for support", async () => {
    const failed = { ...base, id: "d4", makerspace_name: "West Lab", status: "failed", status_label: "Failed", failure_code: "export_failed" };
    request.mockResolvedValue({ count: 1, next: null, previous: null, results: [failed] } as never);
    renderSection();
    expect(await screen.findByText(/The export did not finish\. The space is open again\. .*send this code to support: export_failed/)).toBeInTheDocument();
  });

  it("says before an export that the space is paused, and for how long", async () => {
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Export… South Lab" }));
    expect(await screen.findByText(/Nobody can change South Lab while the export runs: about 15 minutes, plus the time to copy the data\./)).toBeInTheDocument();
  });

  it("keeps the visible preparing action named while its one-use link loads", async () => {
    request.mockImplementation(async (_path, init) => (init?.method ? new Promise(() => {}) : { count: 3, next: null, previous: null, results: moves }) as never);
    renderSection();
    fireEvent.click(await screen.findByText("Download", { selector: "button", exact: true }));
    const preparing = await screen.findByText("Preparing…", { selector: "button", exact: true });
    expect(preparing).toHaveAccessibleName(/^Preparing… East Lab$/);
    expect(preparing).toBeDisabled();
    expect(request).toHaveBeenCalledWith("/admin/platform/selfhost-moves/c3/download-url", { method: "POST", body: "{}" }, "platform");
  });

  it("offers the right controls for each status", async () => {
    renderSection();
    expect(await screen.findByRole("button", { name: "Approve the move of North Lab" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Decline the move of North Lab" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export… South Lab" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download East Lab" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete file… East Lab" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Export… North Lab" })).not.toBeInTheDocument();
  });

  it("exports only to an age public key", async () => {
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Export… South Lab" }));
    const start = await screen.findByRole("button", { name: "Start export" });
    fireEvent.change(screen.getByRole("textbox", { name: "The new server's encryption key (starts with age1)" }), { target: { value: "ssh-ed25519 AAAA" } });
    expect(start).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "The new server's encryption key (starts with age1)" }), { target: { value: AGE } });
    fireEvent.click(start);
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/selfhost-moves/b2/export",
      { method: "POST", body: JSON.stringify({ recipient: AGE }) }, "platform"));
  });

  it("asks for a personal-data window before an export, and shows the form once it is open", async () => {
    const access = { makerspace_id: 1, viewer_is_superadmin: true, pii_visible: false, active: null, space_grants: [], recent: [] };
    const grant = { id: "g1", scope: "space", reason: "Exporting for the move", opened_by: "root", opened_at: "2026-11-01T10:00:00Z",
      expires_at: "2026-11-01T10:30:00Z", closed_at: null, close_reason: "", is_own: true };
    pii.getPiiAccess.mockResolvedValue(access);
    pii.openPiiAccess.mockResolvedValue({ ...access, pii_visible: true, active: grant });
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Export… South Lab" }));
    expect(await screen.findByText(/Open personal data access for South Lab first/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start export" })).not.toBeInTheDocument();
    pii.getPiiAccess.mockResolvedValue({ ...access, pii_visible: true, active: grant });
    fireEvent.click(await screen.findByRole("button", { name: /Open personal data access/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "Reason" }), { target: { value: "Exporting for the move" } });
    fireEvent.click(screen.getByRole("button", { name: "Open for 30 minutes" }));
    expect(await screen.findByRole("button", { name: "Start export" })).toBeInTheDocument();
    expect(pii.openPiiAccess).toHaveBeenCalledWith(1, "Exporting for the move");
  });

  it("filters by status", async () => {
    renderSection();
    await screen.findByText("North Lab");
    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), { target: { value: "exported" } });
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/platform/selfhost-moves?page=1&status=exported", {}, "platform"));
  });
});
