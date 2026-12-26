import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Pairing } from "./tenantMigrationApi";
import { TenantMigrationImports } from "./TenantMigrationImports";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

const receipt = { payload: { operation: "target_abort" }, signer_fingerprint: "s", signature: "sig" };
const pairing: Pairing = { id: "p7", migration_id: "job-1", source_tenant_id: "7", archive_digest: "a", source_deployment_id: "s", source_fingerprint: "s",
  target_deployment_id: "t", target_fingerprint: "t", approved_at: "2026-01-01T00:00:00Z", target_here: true, abort_signed: false, activated_here: false };
const abandoned = { id: "job-1", status: "abandoned", source_makerspace_name: "Forge", failure_detail: "" };
let imports: Array<Record<string, unknown>>;
let calls: string[];

beforeEach(() => {
  imports = []; calls = [];
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.includes("/pairings/")) calls.push(`${options?.method ?? "GET"} ${path.split("/pairings/")[1]}`);
    if (path.endsWith("/abort") || path.endsWith("/receipt")) return { message: "", receipt };
    if (path.endsWith("/imports")) return imports;
    return imports.find(job => path.endsWith(`/imports/${job.id}`)) ?? [];
  });
});

const mount = (row: Pairing, phase: "import" | "cutover" = "cutover") => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <TenantMigrationImports pairings={[row]} phase={phase} /></QueryClientProvider>);
const shownReceipt = () => screen.findByLabelText("Abort receipt: take it to the old server");

it("signs the abort receipt of a linked pair whose import is gone, after a typed confirmation", async () => {
  mount(pairing);
  fireEvent.click(await screen.findByRole("button", { name: /^Sign the abort receipt/ }));
  expect(calls).toEqual([]);
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByLabelText("Type job-1 to confirm"), { target: { value: "job-1" } });
  fireEvent.click(dialog.getByRole("button", { name: "Sign the abort receipt" }));
  expect(await shownReceipt()).toHaveValue(JSON.stringify(receipt, null, 2));
  expect(calls).toEqual(["POST p7/abort"]);
});

it("reads the receipt again when it was signed before", async () => {
  mount({ ...pairing, abort_signed: true });
  fireEvent.click(await screen.findByRole("button", { name: "Show the abort receipt again" }));
  expect(await shownReceipt()).toBeVisible();
  expect(screen.queryByRole("button", { name: /^Sign the abort receipt/ })).toBeNull();
  expect(calls).toEqual(["GET p7/receipt"]);
});

it("offers nothing for a move that succeeded, however old its import is", async () => {
  imports = [{ ...abandoned, id: "another" }];
  mount({ ...pairing, activated_here: true });
  await screen.findByText("Import another");
  expect(screen.queryByRole("button", { name: /^Sign the abort receipt/ })).toBeNull();
});

it("offers nothing on the old server", async () => {
  imports = [{ ...abandoned, id: "another" }];
  mount({ ...pairing, target_here: false });
  await screen.findByText("Import another");
  expect(screen.queryByText("This import is no longer listed here")).toBeNull();
});

it("shows the stored receipt of a given-up import that has no space, on every step", async () => {
  imports = [abandoned];
  mount({ ...pairing, abort_signed: true }, "import");
  fireEvent.click(await screen.findByRole("button", { name: "Show the abort receipt again" }));
  expect(await shownReceipt()).toBeVisible();
  expect(screen.queryByRole("button", { name: /for good/ })).toBeNull();
  expect(calls).toEqual(["GET p7/receipt"]);
});
