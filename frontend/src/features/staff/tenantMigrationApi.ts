import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import type {
  ClosureApproval,
  ClosureApprovalCreate,
  ClosureIdentity,
  CutoverOutcome,
  CutoverReceiptRequest,
  DataExportDownloadUrl,
  DeploymentIdentity,
  ImportCreate,
  ImportDecisionList,
  ImportIdentityDecision,
  ImportJob as GeneratedImportJob,
  ImportRun,
  MigrationExportCreate,
  MigrationExportJob as GeneratedMigrationExportJob,
  Pairing as GeneratedPairing,
  PairingCreate,
  PendingClosure,
  ReceiptEnvelope,
  VerificationReport as GeneratedVerificationReport,
} from "../../generated/api";

export type {
  ClosureApproval,
  ClosureIdentity,
  CutoverOutcome,
  DeploymentIdentity,
  ImportIdentityDecision,
  PendingClosure,
  ReceiptEnvelope,
} from "../../generated/api";

// Compatible both before and after the upload fields/status are regenerated.
export type ImportJob = Omit<GeneratedImportJob, "status" | "upload_total_bytes" | "upload_received_bytes"> & {
  status?: GeneratedImportJob["status"] | "uploading";
  upload_total_bytes: number | null;
  upload_received_bytes: number;
};

export type Pairing = GeneratedPairing & {
  /** This server is the new one, so it can sign the abort receipt. */
  target_here?: boolean;
  abort_signed?: boolean;
  /** The switch-over receipt was used here: the move succeeded, so nothing is left to sign. */
  activated_here?: boolean;
};

export type VerificationReport = GeneratedVerificationReport & {
  /** Rows that named a record the archive does not hold; absent on older imports. */
  deleted_record_references?: { record: string; deleted_record: string; count: number }[];
};

// Compatible both before and after the write-freeze fields are regenerated.
export type MigrationExportJob = Omit<GeneratedMigrationExportJob, "source_freeze" | "source_freeze_seconds_left"> & {
  /** held, expired, stale or migrated_out; null until the export is available. */
  source_freeze?: string | null;
  source_freeze_seconds_left?: number | null;
};

export const tenantMigrationKeys = {
  all: ["tenant-migration"] as const,
  deploymentIdentity: ["tenant-migration", "deployment-identity"] as const,
  pairings: ["tenant-migration", "pairings"] as const,
  movedOut: ["tenant-migration", "moved-out"] as const,
  imports: ["tenant-migration", "imports"] as const,
  import: (jobId: string) => ["tenant-migration", "imports", jobId] as const,
  identities: (jobId: string) => ["tenant-migration", "imports", jobId, "identities"] as const,
  verification: (jobId: string) => ["tenant-migration", "imports", jobId, "verification"] as const,
  closure: (makerspaceId: number) => ["tenant-migration", makerspaceId, "closure"] as const,
  approvals: (makerspaceId: number) => ["tenant-migration", makerspaceId, "approvals"] as const,
  exports: (makerspaceId: number) => ["tenant-migration", makerspaceId, "exports"] as const,
  export: (makerspaceId: number, jobId: string) => ["tenant-migration", makerspaceId, "exports", jobId] as const,
};

/** One move that left this server; `can_recover` ends when the space was reopened here. */
export type SpaceMove = {
  id: number | string;
  makerspace: { id: number; name: string; slug: string; archived_at: string | null };
  pairing_id: string; migration_id: string; archive_digest: string;
  target_deployment_id: string; target_fingerprint: string;
  state: "migrated_out" | "reopened"; migrated_out_at: string; reopened_at: string | null;
  receipt_id: string; can_recover: boolean;
  /** Opened again without proof from the new server, whose copy may still come back. */
  reopened_without_receipt?: boolean;
};

const sourceBase = (makerspaceId: number) =>
  `/admin/makerspace/${makerspaceId}/tenant-migration`;
const platformBase = "/admin/platform/tenant-migrations";

export const getDeploymentIdentity = () =>
  staffRequest<DeploymentIdentity>(`${platformBase}/deployment-identity`);
export const listPairings = () => staffRequest<Pairing[]>(`${platformBase}/pairings`);
export const createPairing = (payload: PairingCreate) =>
  staffRequest<Pairing>(`${platformBase}/pairings`, {
    method: "POST", body: JSON.stringify(payload),
  });

export const listImports = () => staffRequest<ImportJob[]>(`${platformBase}/imports`);
export function createImport(payload: Omit<ImportCreate, "archive"> & { archive: File }) {
  const body = new FormData();
  body.append("archive", payload.archive);
  body.append("source_archive_digest", payload.source_archive_digest);
  return staffRequest<ImportJob>(`${platformBase}/imports`, { method: "POST", body });
}
export const getImport = (jobId: string) =>
  staffRequest<ImportJob>(`${platformBase}/imports/${jobId}`);
export const startImportUpload = (payload: { source_archive_digest: string; archive_bytes: number }) =>
  staffRequest<ImportJob>(`${platformBase}/imports/uploads`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const uploadImportChunk = (jobId: string, offset: number, chunk: Blob) =>
  staffRequest<ImportJob>(`${platformBase}/imports/${jobId}/archive`, {
    method: "PATCH", body: chunk,
    headers: { "Content-Type": "application/offset+octet-stream", "Upload-Offset": String(offset) },
  });
export const completeImportUpload = (jobId: string) =>
  staffRequest<ImportJob>(`${platformBase}/imports/${jobId}/archive/complete`, { method: "POST" });
export const listImportIdentities = (jobId: string) =>
  staffRequest<ClosureIdentity[]>(`${platformBase}/imports/${jobId}/identity-decisions`);
/** `without_address` (backend-B07 r5) and `other_address` (r6): the server takes them before the generated types are regenerated. */
export type IdentityDecisionInput = ImportIdentityDecision & { without_address?: boolean; other_address?: boolean };
/** The archived ids a 400 refusal with `code` lists under `key`; empty for any other error. */
function refusedIds(error: unknown, code: string, key: string): string[] {
  if (!(error instanceof StructuredApiError) || error.code !== code) return [];
  const ids = error.body[key];
  return Array.isArray(ids) ? ids.map(String) : [];
}
/** People refused because an account here already uses their address (400 `address_held_here`). */
export const addressHeldIds = (error: unknown) => refusedIds(error, "address_held_here", "address_held");
/** Linked people whose account here has another address, or none, until confirmed (400 `address_differs`, backend-B07 r6). */
export const addressDiffersIds = (error: unknown) => refusedIds(error, "address_differs", "address_differs");
/** Linked people whose account here is closed, erased, or a walk-in given staff roles (400 `account_unlinkable`, backend-B07 r8). */
export const accountUnlinkableIds = (error: unknown) => refusedIds(error, "account_unlinkable", "account_unlinkable");
export const submitIdentityDecisions = (jobId: string, payload: Omit<ImportDecisionList, "decisions"> & { decisions: IdentityDecisionInput[] }) =>
  staffRequest<ImportJob>(`${platformBase}/imports/${jobId}/identity-decisions`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const runImport = (jobId: string, payload: ImportRun) =>
  staffRequest<ImportJob>(`${platformBase}/imports/${jobId}/run`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const getVerification = (jobId: string) =>
  staffRequest<VerificationReport>(`${platformBase}/imports/${jobId}/verification`);
export const activateTarget = (jobId: string, pairingId: string, payload: CutoverReceiptRequest) =>
  staffRequest<CutoverOutcome>(`${platformBase}/imports/${jobId}/pairings/${pairingId}/activate`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const abortTarget = (jobId: string, pairingId: string) =>
  staffRequest<CutoverOutcome>(`${platformBase}/imports/${jobId}/pairings/${pairingId}/abort`, {
    method: "POST",
  });

export const spaceMovesPath = `${platformBase}/moves`;
/** The receipts this server already stored. Reading one never signs or changes anything. */
export const getMoveReceipt = (moveId: number | string) =>
  staffRequest<{ receipt: ReceiptEnvelope }>(`${spaceMovesPath}/${moveId}/receipt`);
export const getTargetReceipt = (jobId: string, pairingId: string) =>
  staffRequest<{ receipt: ReceiptEnvelope }>(`${platformBase}/imports/${jobId}/pairings/${pairingId}/receipt`);

export const getDisclosureClosure = (makerspaceId: number) =>
  staffRequest<PendingClosure & { encryption_on?: boolean }>(`${sourceBase(makerspaceId)}/disclosure-closure`);
export const listDisclosureApprovals = (makerspaceId: number) =>
  staffRequest<ClosureApproval[]>(`${sourceBase(makerspaceId)}/disclosure-approvals`);
export const approveDisclosure = (makerspaceId: number, payload: ClosureApprovalCreate) =>
  staffRequest<ClosureApproval>(`${sourceBase(makerspaceId)}/disclosure-approvals`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const revokeDisclosure = (makerspaceId: number, approvalId: string) =>
  staffRequest<ClosureApproval>(`${sourceBase(makerspaceId)}/disclosure-approvals/${approvalId}/revoke`, {
    method: "POST",
  });
export const listMigrationExports = (makerspaceId: number) =>
  staffRequest<MigrationExportJob[]>(`${sourceBase(makerspaceId)}/exports`);
export const createMigrationExport = (makerspaceId: number, payload: MigrationExportCreate) =>
  staffRequest<MigrationExportJob>(`${sourceBase(makerspaceId)}/exports`, {
    method: "POST", body: JSON.stringify(payload),
  });
export const getMigrationExport = (makerspaceId: number, jobId: string) =>
  staffRequest<MigrationExportJob>(`${sourceBase(makerspaceId)}/exports/${jobId}`);
export const issueMigrationDownload = (makerspaceId: number, jobId: string) =>
  staffRequest<DataExportDownloadUrl>(`${sourceBase(makerspaceId)}/exports/${jobId}/download-url`, {
    method: "POST",
  });
export const quiesceSource = (makerspaceId: number, jobId: string) =>
  staffRequest<CutoverOutcome>(`${sourceBase(makerspaceId)}/exports/${jobId}/quiesce`, { method: "POST" });
export const archiveSource = (makerspaceId: number, pairingId: string) =>
  staffRequest<CutoverOutcome>(`${sourceBase(makerspaceId)}/pairings/${pairingId}/archive-source`, { method: "POST" });
export const recoverSource = (makerspaceId: number, pairingId: string, payload: CutoverReceiptRequest) =>
  staffRequest<CutoverOutcome>(`${sourceBase(makerspaceId)}/pairings/${pairingId}/recover`, {
    method: "POST", body: JSON.stringify(payload),
  });
