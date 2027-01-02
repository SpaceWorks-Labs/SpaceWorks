import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { TenantMigrationExports } from "./TenantMigrationExports";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const digest = "a".repeat(64);
const pairing = {
  id: "pairing-1", migration_id: "import-1", source_tenant_id: "7", archive_digest: digest,
  source_deployment_id: "source", source_fingerprint: "s".repeat(64),
  target_deployment_id: "target", target_fingerprint: "t".repeat(64), approved_at: "2026-01-01T00:00:00Z",
  target_here: false, activated_here: false, abort_signed: false,
};
let job: Record<string, unknown>;
let renew: () => Promise<unknown>;

function renewals() {
  return staffRequest.mock.calls.filter(([path, options]) => options?.method === "POST" && path.endsWith("/exports/export-1/quiesce")).length;
}

function renderExports(active = true) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
      <TenantMigrationExports makerspaceId={7} tenantName="Forge" pairings={[pairing]} active={active} phase="cutover" />
    </QueryClientProvider>,
  );
}

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  job = {
    id: "export-1", status: "available", closure_digest: digest, archive_digest: digest, format_version: 1,
    source_retention_notice: "", created_at: "2026-01-01T00:00:00Z", expires_at: "2026-01-02T00:00:00Z",
    source_freeze: "held", source_freeze_seconds_left: 7200,
  };
  renew = () => Promise.resolve({ message: "renewed" });
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, options?: RequestInit) => {
    if (options?.method === "POST") return renew();
    if (path.endsWith("/exports")) return Promise.resolve([job]);
    if (path.endsWith("/exports/export-1")) return Promise.resolve({ ...job });
    return Promise.resolve([]);
  });
});
afterEach(() => { vi.useRealTimers(); });

describe("the write freeze behind a migration export", () => {
  it("is renewed every ten minutes while the move is open, also on the other steps", async () => {
    renderExports(false);
    await pass(0);
    expect(renewals()).toBe(0);
    await pass(601_000);
    expect(renewals()).toBe(1);
    await pass(601_000);
    expect(renewals()).toBe(2);
  });

  it("is renewed well before a short lease runs out, and at most once a minute after a failure", async () => {
    job.source_freeze_seconds_left = 90;
    renew = () => Promise.reject(new Error("offline"));
    renderExports();
    await pass(30_000);
    expect(renewals()).toBe(1);
    await pass(59_000);
    expect(renewals()).toBe(1);
    await pass(2_000);
    expect(renewals()).toBe(2);
  });

  it("stops renewing and says what to do when the server reports the freeze was lost", async () => {
    renew = () => {
      job = { ...job, source_freeze: "expired", source_freeze_seconds_left: null };
      return Promise.reject(new StructuredApiError(409, { detail: "Export again and pair again.", code: "tenant_migration_stale_owner" }));
    };
    renderExports();
    await pass(0);
    expect(screen.getByText(/Changes to Forge are paused/)).toBeInTheDocument();
    await pass(601_000);
    expect(screen.getByRole("alert")).toHaveTextContent("The pause on Forge ran out before the switch-over");
    for (const name of ["Pause writes to Forge", "Archive source Forge"]) {
      expect(screen.getByRole("button", { name: new RegExp(`^${name}`) })).toHaveAttribute("aria-disabled", "true");
    }
    await pass(3_600_000);
    expect(renewals()).toBe(1);
  });

  it("refuses an export whose source was reopened", async () => {
    job.source_freeze = "stale";
    job.source_freeze_seconds_left = null;
    renderExports();
    await pass(0);
    expect(screen.getByText(/Forge may have changed since this export was made/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Archive source Forge/ })).toHaveAttribute("aria-disabled", "true");
    await pass(3_600_000);
    expect(renewals()).toBe(0);
  });

  it("can still fetch the receipt of a source that already moved", async () => {
    job.source_freeze = "migrated_out";
    job.source_freeze_seconds_left = null;
    renderExports();
    await pass(0);
    expect(screen.getByRole("button", { name: /^Archive source Forge/ })).not.toHaveAttribute("aria-disabled", "true");
    await pass(3_600_000);
    expect(renewals()).toBe(0);
  });
});
