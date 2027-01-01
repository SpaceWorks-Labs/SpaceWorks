import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { TenantMigrationPanel } from "../TenantMigrationPanel";

// UI-GAP-PLAT: the six move-a-space stages (disclosure, pairing, export, import, identities, upload) by job state.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

// The personal-data window is open: the people are listed only once that is known.
vi.mock("../../../lib/api/piiAccess", async original => ({ ...(await original<object>()),
  getPiiAccess: () => Promise.resolve({ viewer_is_superadmin: true, pii_visible: true }) }));

const digest = "a".repeat(64);
const identity = { id: 11, username: "ada", email: "ada@example.test", first_name: "Ada", last_name: "Maker", display_name: "Ada Maker",
  phone: "+15550001111", date_joined: "2026-01-01T00:00:00Z" };
const importJob = (over: object = {}) => ({ id: "11111111-1111-1111-1111-111111111111", source_archive_digest: digest, source_makerspace_id: "7",
  source_makerspace_name: "Forge", source_makerspace_slug: "forge", source_deployment_id: "src", identity_count: "1",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", expires_at: "2026-01-02T00:00:00Z",
  source_retention_notice: "Archives are outside the purge guarantee.", ...over });
const exportJob = (over: object = {}) => ({ id: "export-1", status: "available", closure_digest: digest, archive_digest: digest, format_version: 1,
  source_retention_notice: "Archives are outside the purge guarantee.", created_at: "now", expires_at: "later", ...over });
const approval = (over: object = {}) => ({ id: "ap1", closure_digest: digest, identity_count: "1", approved_count: "1", approved_at: "now", revoked_at: null, ...over });
const pairing = { id: "22222222-2222-2222-2222-222222222222", migration_id: importJob().id, source_tenant_id: "7", archive_digest: digest,
  source_deployment_id: "src", source_fingerprint: "s".repeat(64), target_deployment_id: "tgt", target_fingerprint: "t".repeat(64), approved_at: "now" };

type State = { approvals?: unknown[]; exports?: unknown[]; imports?: unknown[]; pairings?: unknown[]; write?: (path: string, init: RequestInit) => unknown };
function install(state: State = {}) {
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") {
      const out = state.write?.(path, init) ?? {};
      return out instanceof Error ? Promise.reject(out) : Promise.resolve(out);
    }
    if (path.endsWith("/disclosure-closure")) return Promise.resolve({ digest, identities: [identity] });
    if (path.endsWith("/disclosure-approvals")) return Promise.resolve(state.approvals ?? []);
    if (path.endsWith("/exports")) return Promise.resolve(state.exports ?? []);
    if (/\/exports\/[^/]+$/.test(path)) return Promise.resolve(state.exports?.[0] ?? {});
    if (path.endsWith("/deployment-identity")) return Promise.resolve({ algorithm: "ed25519", deployment_id: "tgt", public_key: "k", fingerprint: "f".repeat(64), age_recipient: "age1x" });
    if (path.endsWith("/pairings")) return Promise.resolve(state.pairings ?? []);
    if (path.endsWith("/imports")) return Promise.resolve(state.imports ?? []);
    if (path.endsWith("/identity-decisions")) return Promise.resolve([identity]);
    if (/\/imports\/[^/]+$/.test(path)) return Promise.resolve(state.imports?.[0] ?? {});
    return Promise.resolve({});
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  render(<QueryClientProvider client={qc}><TenantMigrationPanel makerspace={{ id: 7, name: "Forge", slug: "forge", public_code: "forge",
    telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} /></QueryClientProvider>);
  return invalidate;
}
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
const stages = ["review what moves", "link the two servers", "encrypt export", "import & resolve", "verify & materialise", "switch over"];
async function goToStep(index: number) {
  for (let guard = 0; guard < 12; guard++) {
    const next = await screen.findByRole("button", { name: /^(Continue to |Review what moves again)/ });
    // A blocked step is aria-disabled (still "enabled" to the DOM), so wait for the block itself to lift.
    await waitFor(() => { expect(next).toBeEnabled(); expect(next).not.toHaveAttribute("aria-disabled"); });
    const label = next.textContent ?? "";
    const current = label.startsWith("Review what moves again") ? 5 : stages.indexOf(label.replace(/^Continue to /, "").toLowerCase()) - 1;
    if (current === index) return;
    fireEvent.click(current < index ? next : screen.getByRole("button", { name: "Previous step" }));
  }
  throw new Error(`Could not reach step ${index}`);
}
async function confirmAction(title: string) {
  fireEvent.click(await screen.findByRole("button", { name: title + "…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("Type Forge to confirm"), { target: { value: "Forge" } });
  fireEvent.click(within(dialog).getByRole("button", { name: title }));
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("disclosure review by approval state", () => {
  it("an approval of the current closure reads Approved, locks the people and offers Revoke", async () => {
    install({ approvals: [approval()] });
    await goToStep(0);
    expect(await screen.findByText("Approved")).toBeVisible();
    expect(screen.getByText("1 of 1 identities approved for this digest.")).toBeVisible();
    expect(screen.getByRole("checkbox", { name: /Ada Maker/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Approve exact closure" })).toBeNull();
  });
  it("revoking confirms first, says exports stop, then sends the revoke and reloads the approvals", async () => {
    const invalidate = install({ approvals: [approval()] });
    await goToStep(0);
    fireEvent.click(await screen.findByRole("button", { name: /^Revoke approval/ }));
    expect(screen.getByText(/Exports can no longer be created from this closure/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke approval" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/makerspace/7/tenant-migration/disclosure-approvals/ap1/revoke");
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["tenant-migration", 7, "approvals"] }));
  });
  it("a revoked approval does not count: the review is required again", async () => {
    install({ approvals: [approval({ revoked_at: "then" })] });
    expect(await screen.findByText("Review required")).toBeVisible();
    expect(screen.getByRole("button", { name: "Approve exact closure" })).toBeDisabled();
  });
  it("a refused approval shows the server's sentence in an alert and keeps the ticks", async () => {
    install({ write: () => new StructuredApiError(409, { detail: "The list of people changed. Review it again.", code: "closure_changed" }) });
    const person = await screen.findByRole("checkbox", { name: /Ada Maker/ });
    fireEvent.click(person);
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed every person/ }));
    fireEvent.click(screen.getByRole("button", { name: "Approve exact closure" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The list of people changed. Review it again.");
    expect(person).toBeChecked();
  });
  it("a second click on Approve while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    install();
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(path.endsWith("/disclosure-closure") ? { digest, identities: [identity] } : []));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I reviewed every person/ }));
    fireEvent.click(screen.getByRole("button", { name: "Approve exact closure" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Approving exact closure/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(approval());
  });
});

describe("pairing by input state", () => {
  it("none pinned says so", async () => {
    install();
    await goToStep(1);
    expect(await screen.findByText("No migration pairings are pinned on this deployment.")).toBeVisible();
  });
  it("a pinned pairing lists its job and both fingerprints", async () => {
    install({ pairings: [pairing] });
    await goToStep(1);
    expect(await screen.findByText(`Migration ${pairing.migration_id} · archive ${digest}`)).toBeVisible();
  });
  it("identities that are not JSON are refused in plain words and nothing is sent", async () => {
    install();
    await goToStep(1);
    fireEvent.change(await screen.findByLabelText("Migration/import job ID"), { target: { value: "m" } });
    fireEvent.change(screen.getByLabelText("Source space ID"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Archive digest"), { target: { value: digest } });
    fireEvent.change(screen.getByLabelText("Source deployment identity JSON"), { target: { value: "not json" } });
    fireEvent.click(screen.getByRole("button", { name: "Pin this deployment pairing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Source and target deployment identities must be valid JSON objects.");
    expect(writes()).toHaveLength(0);
  });
  it("a refused pairing shows the server's sentence in an alert and keeps the typed fields", async () => {
    install({ write: () => new StructuredApiError(409, { detail: "This job already has a different pairing.", code: "pairing_conflict" }) });
    await goToStep(1);
    const job = await screen.findByLabelText("Migration/import job ID");
    fireEvent.change(job, { target: { value: "m" } });
    fireEvent.change(screen.getByLabelText("Source space ID"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Archive digest"), { target: { value: digest } });
    fireEvent.change(screen.getByLabelText("Source deployment identity JSON"), { target: { value: "{}" } });
    fireEvent.click(screen.getByRole("button", { name: "Pin this deployment pairing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This job already has a different pairing.");
    expect(job).toHaveValue("m");
  });
  it("a second click on Pin while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    install();
    await goToStep(1);
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(path.endsWith("/deployment-identity") ? { algorithm: "ed25519", deployment_id: "tgt", public_key: "k", fingerprint: "f".repeat(64), age_recipient: "age1x" } : []));
    fireEvent.change(await screen.findByLabelText("Migration/import job ID"), { target: { value: "m" } });
    fireEvent.change(screen.getByLabelText("Source space ID"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Archive digest"), { target: { value: digest } });
    fireEvent.change(screen.getByLabelText("Source deployment identity JSON"), { target: { value: "{}" } });
    fireEvent.click(screen.getByRole("button", { name: "Pin this deployment pairing" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Pinning identities/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(pairing);
  });
});

describe("export by job state", () => {
  const exportStep = async (state: State) => { const invalidate = install({ approvals: [approval()], pairings: [pairing], ...state }); await goToStep(2); return invalidate; };
  it("no current approval disables Create and says to approve the list first", async () => {
    install({ pairings: [pairing] });
    await goToStep(2);
    expect(await screen.findByText("Approve the current list first")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create encrypted migration export" })).toHaveAttribute("aria-disabled", "true");
  });
  it("creating needs the target key, sends the approval and key once, then reloads the exports", async () => {
    const invalidate = await exportStep({ write: () => exportJob({ status: "pending" }) });
    const create = await screen.findByRole("button", { name: "Create encrypted migration export" });
    expect(create).toHaveAttribute("aria-disabled", "true");
    expect(create).toHaveAccessibleDescription("Enter the new server's encryption key.");
    fireEvent.change(screen.getByLabelText("The new server's encryption key (starts with age1)"), { target: { value: " age1abc " } });
    fireEvent.click(create);
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toEqual({ approval_id: "ap1", target_age_recipient: "age1abc" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["tenant-migration", 7, "exports"] }));
  });
  it("a refused create shows the server's sentence in an alert", async () => {
    await exportStep({ write: () => new StructuredApiError(400, { target_age_recipient: ["That is not an age1 key."] }) });
    fireEvent.change(await screen.findByLabelText("The new server's encryption key (starts with age1)"), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: "Create encrypted migration export" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That is not an age1 key.");
  });
  it("a second click on Create while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    await exportStep({});
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(path.endsWith("/disclosure-approvals") ? [approval()] : path.endsWith("/disclosure-closure") ? { digest, identities: [identity] } : []));
    fireEvent.change(await screen.findByLabelText("The new server's encryption key (starts with age1)"), { target: { value: "age1abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Create encrypted migration export" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Requesting encrypted export/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(exportJob());
  });
  it("a failed export shows its reason in an alert and offers no download", async () => {
    await exportStep({ exports: [exportJob({ status: "failed", failure_detail: "Disk full on the source." })] });
    expect(await screen.findByRole("alert")).toHaveTextContent("Disk full on the source.");
    expect(screen.queryByRole("button", { name: "Download one-use archive" })).toBeNull();
  });
  it("a running export offers no download until it is available", async () => {
    await exportStep({ exports: [exportJob({ status: "running", archive_digest: "" })] });
    expect(await screen.findByText("Running")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Download one-use archive" })).toBeNull();
  });
  it("pausing writes confirms with the space name, then says writes are frozen", async () => {
    await exportStep({ exports: [exportJob()], write: () => ({ message: "paused" }) });
    await goToStep(5);
    await confirmAction("Pause writes to Forge");
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/makerspace/7/tenant-migration/exports/export-1/quiesce");
    // The layout owns a second (empty) live region, so find the message itself and check it is a status.
    const frozen = await screen.findByText("Source writes are frozen for this switch-over.", {}, { timeout: 3000 });
    expect(frozen.closest('[role="status"]')).not.toBeNull();
  });
  it("a refused archive shows the server's sentence in an alert", async () => {
    await exportStep({ exports: [exportJob()], write: () => new StructuredApiError(409, { detail: "Pause writes before archiving the source.", code: "not_quiesced" }) });
    await goToStep(5);
    await confirmAction("Archive source Forge");
    expect(await screen.findByRole("alert")).toHaveTextContent("Pause writes before archiving the source.");
  });
  it("recover stays disabled until a valid signed target receipt is pasted", async () => {
    await exportStep({ exports: [exportJob()] });
    await goToStep(5);
    // Blocked with its reason: focusable (aria-disabled), and a click opens no confirmation.
    const recover = await screen.findByRole("button", { name: "Recover source Forge…" });
    expect(recover).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(recover);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("import by job state", () => {
  it("a job still being inspected says identity decisions come when it finishes", async () => {
    install({ imports: [importJob({ status: "pending" })] });
    await goToStep(3);
    expect(await screen.findByText(/Decrypting and verifying the encrypted archive/)).toBeVisible();
  });
  it("a failed job shows its reason in an alert", async () => {
    install({ imports: [importJob({ status: "failed", failure_detail: "The archive key did not match." })] });
    await goToStep(3);
    expect(await screen.findByRole("alert")).toHaveTextContent("The archive key did not match.");
  });
  it("an interrupted upload names how far it got and refuses a file of the wrong size", async () => {
    install({ imports: [importJob({ status: "uploading", upload_total_bytes: 100, upload_received_bytes: 40 })] });
    await goToStep(3);
    expect(await screen.findByText(/Upload interrupted at 40 of 100 bytes/)).toBeVisible();
    const resume = screen.getByRole("button", { name: "Resume upload" });
    expect(resume).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Original encrypted archive"), { target: { files: [new File(["x"], "a.age")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("The file size differs from the original archive.");
    expect(resume).toBeDisabled();
  });
  it("awaiting identities: a link-existing choice without a target person keeps Submit disabled", async () => {
    install({ imports: [importJob({ status: "awaiting_identity" })] });
    await goToStep(3);
    fireEvent.change(await screen.findByRole("combobox", { name: "Identity resolution for Ada Maker" }), { target: { value: "link_existing" } });
    expect(screen.getByRole("button", { name: "Submit all identity decisions" })).toBeDisabled();
  });
  it("a refused decision shows the server's sentence in an alert and keeps the choices", async () => {
    install({ imports: [importJob({ status: "awaiting_identity" })], write: () => new StructuredApiError(409, { detail: "That account is already linked.", code: "already_linked" }) });
    await goToStep(3);
    const membership = await screen.findByRole("combobox", { name: "Membership for Ada Maker" });
    fireEvent.change(membership, { target: { value: "no_membership" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That account is already linked.");
    expect(membership).toHaveValue("no_membership");
  });
  it("a second click on Submit decisions while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    install({ imports: [importJob({ status: "awaiting_identity" })] });
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(path.endsWith("/identity-decisions") ? [identity] : path.endsWith("/imports") ? [importJob({ status: "awaiting_identity" })] : path.endsWith("/disclosure-closure") ? { digest, identities: [] } : path.includes("/imports/") ? importJob({ status: "awaiting_identity" }) : []));
    await goToStep(3);
    // Submit stays off until the archived identities load; click only once it can be pressed.
    const submit = await screen.findByRole("button", { name: "Submit all identity decisions" });
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.click(submit);
    await waitFor(() => expect(screen.getByRole("button", { name: /Submitting decisions/ })).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: /Submitting decisions/ }));
    expect(writes()).toHaveLength(1);
    finish(importJob({ status: "ready" }));
  });
  it("a ready job keeps Run import disabled until the person confirms the review, and a refusal shows in an alert", async () => {
    install({ imports: [importJob({ status: "ready" })], pairings: [pairing],
      write: () => new StructuredApiError(409, { detail: "The target slug is already taken.", code: "slug_taken" }) });
    await goToStep(4);
    const run = await screen.findByRole("button", { name: "Run reviewed import" });
    expect(run).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed every per-person identity decision/ }));
    fireEvent.click(run);
    expect(await screen.findByRole("alert")).toHaveTextContent("The target slug is already taken.");
  });
  it("a second click on Run import while it is starting sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    install({ imports: [importJob({ status: "ready" })], pairings: [pairing] });
    await goToStep(4);
    api.staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; })
      : Promise.resolve(path.endsWith("/imports") ? [importJob({ status: "ready" })] : path.endsWith("/identity-decisions") ? [identity] : path.includes("/imports/") ? importJob({ status: "ready" }) : []));
    fireEvent.click(await screen.findByRole("checkbox", { name: /I reviewed every per-person identity decision/ }));
    fireEvent.click(screen.getByRole("button", { name: "Run reviewed import" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Starting materialization/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(importJob({ status: "materializing" }));
  });
  it("a completed job with no pairing says to link the servers first and offers no switch-over action", async () => {
    install({ imports: [importJob({ status: "completed", target_lifecycle_state: "importing" })] });
    await goToStep(5);
    expect(await screen.findByText("Link the matching server pairing before switch-over actions become available.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Activate target/ })).toBeNull();
  });
});
