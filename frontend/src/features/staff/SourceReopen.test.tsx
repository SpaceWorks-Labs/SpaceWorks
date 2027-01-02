import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { ForceReopenSource } from "./ForceReopenSource";
import { ReopenPausedSpace } from "./ReopenPausedSpace";
import type { SourcePause } from "./sourceReopenApi";
import { TenantMigrationImports } from "./TenantMigrationImports";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest }));

const posts: Array<[string, unknown]> = [];
let pause: SourcePause;
let imports: Array<Record<string, unknown>>;
let refusal: StructuredApiError | null;
const receipt = { payload: { operation: "target_abort" }, signer_fingerprint: "s", signature: "sig" };

beforeEach(() => {
  posts.length = 0; imports = []; refusal = null;
  pause = { state: "paused", can_reopen: true, reason: "", lease_expires_at: "2026-12-24T12:00:00Z", fencing_token: 7 };
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
    if (options?.method === "POST") {
      posts.push([path, options.body ? JSON.parse(String(options.body)) : undefined]);
      if (refusal) throw refusal;
      if (path.endsWith("/source-pause")) pause = { ...pause, state: "open", can_reopen: false };
      if (path.endsWith("/abort")) { imports = imports.map(job => ({ ...job, status: "abandoned" })); return { message: "aborted", receipt }; }
      return pause;
    }
    if (path.endsWith("/source-pause")) return pause;
    if (path.endsWith("/imports")) return imports;
    return imports.find(job => path.endsWith(`/imports/${job.id}`)) ?? [];
  });
});

const mount = (ui: ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

async function confirmTyped(action: string, name: string) {
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${action}`) }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByLabelText(`Type ${name} to confirm`), { target: { value: name } });
  for (const box of dialog.queryAllByRole("checkbox")) fireEvent.click(box);
  fireEvent.click(dialog.getByRole("button", { name: action }));
}

it("ends an unused pause after the name was typed, with the pause the operator saw", async () => {
  mount(<ReopenPausedSpace makerspaceId={7} tenantName="Forge" />);
  await confirmTyped("Reopen Forge", "Forge");
  expect(await screen.findByText(/People can change Forge again\. To move it/)).toBeVisible();
  expect(posts).toEqual([["/admin/makerspace/7/tenant-migration/source-pause", { confirm: "Forge", fencing_token: 7 }]]);
  expect(screen.queryByRole("button", { name: /^Reopen Forge/ })).toBeNull();
});

it.each([
  ["running", /still working on this space/], ["held", /The pause has not run out yet/],
] as const)("keeps a pause that is %s and says why", async (reason, text) => {
  pause = { ...pause, can_reopen: false, reason };
  mount(<ReopenPausedSpace makerspaceId={7} tenantName="Forge" />);
  expect(await screen.findByRole("button", { name: /^Reopen Forge/ })).toHaveAttribute("aria-disabled", "true");
  expect(screen.getByText(text)).toBeInTheDocument();
});

it("shows nothing while the space is open or has moved", async () => {
  pause = { ...pause, state: "migrated_out", can_reopen: false, reason: "migrated_out" };
  mount(<ReopenPausedSpace makerspaceId={7} tenantName="Forge" />);
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  expect(screen.queryByRole("button")).toBeNull();
});

it("names the risk before it reopens a space whose new server is gone", async () => {
  const onReopened = vi.fn();
  mount(<ForceReopenSource makerspaceId={7} pairingId="p7" spaceName="Forge" onReopened={onReopened} />);
  fireEvent.click(screen.getByRole("button", { name: /^Reopen Forge without a receipt/ }));
  expect(within(screen.getByRole("dialog")).getByText(/is open in two places.*receipt is withdrawn.*closed to everyone but you.*already active, archive it there; no receipt is needed/)).toBeVisible();
  expect(posts).toEqual([]);
  fireEvent.change(screen.getByLabelText("Type Forge to confirm"), { target: { value: "Forge" } });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reopen Forge without a receipt" }));
  await waitFor(() => expect(onReopened).toHaveBeenCalled());
  expect(posts).toEqual([["/admin/makerspace/7/tenant-migration/pairings/p7/force-reopen", { confirm: "Forge" }]]);
});

const failed = { id: "job-1", status: "failed", source_makerspace_name: "Forge", failure_detail: "The archive could not be read." };
const pairing = { id: "p7", migration_id: "job-1", source_tenant_id: "7", archive_digest: "a", source_deployment_id: "s", source_fingerprint: "s",
  target_deployment_id: "t", target_fingerprint: "t", approved_at: "2026-01-01T00:00:00Z",
  target_here: true, activated_here: false, abort_signed: false };

it("a failed import gives the receipt that lets the old server reopen", async () => {
  imports = [failed];
  mount(<TenantMigrationImports pairings={[pairing]} />);
  await confirmTyped("Stop the import of Forge for good", "Forge");
  expect(await screen.findByLabelText(/^Abort receipt/)).toHaveValue(JSON.stringify(receipt, null, 2));
  expect(posts.map(([path]) => path)).toEqual(["/admin/platform/tenant-migrations/imports/job-1/pairings/p7/abort"]);
});

it.each([["materializing"], ["finalizing"], ["completed"]])("does not offer it while the import is %s", async (status) => {
  imports = [{ ...failed, status, failure_detail: "" }];
  mount(<TenantMigrationImports pairings={[pairing]} />);
  await screen.findByText("Import job-1");
  expect(screen.queryByRole("button", { name: /for good/ })).toBeNull();
});
