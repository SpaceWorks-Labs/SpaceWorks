import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { DangerZone } from "../../components/ui";
import { useMigrationConfirmation } from "./MigrationConfirmation";
import { MoveLeftOutNotes } from "./TenantMigrationLeftOut";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  abortTarget,
  activateTarget,
  getImport,
  getTargetReceipt,
  getVerification,
  listImports,
  runImport,
  tenantMigrationKeys,
  type ImportJob,
  type Pairing,
  type ReceiptEnvelope,
  type VerificationReport,
} from "./tenantMigrationApi";
import { AbortedImportPurge } from "./AbortedImportPurge";
import { PairingAbortReceipt } from "./PairingAbortReceipt";
import { TenantMigrationIdentityDecisions } from "./TenantMigrationIdentityDecisions";
import { ImportUploadResume, useImportArchiveUpload } from "./TenantMigrationUpload";
import { AbortReceiptOutput, ErrorText, parseReceipt, StatusPill } from "./tenantMigrationUi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedForm } from "../../lib/unsavedWork";

export function TenantMigrationImports({ pairings, active = true, phase = "import" }: { pairings: Pairing[]; active?: boolean; phase?: "import" | "verify" | "cutover" }) {
  const [archive, setArchive] = useState<File | null>(null);
  const [digest, setDigest] = useState("");
  const sent = useUnsavedForm([archive?.name, digest]);
  const imports = useQuery({
    queryKey: tenantMigrationKeys.imports,
    queryFn: listImports,
  });
  const { upload: create, activeJobId } = useImportArchiveUpload();

  return (
    <>
      {active && phase === "import" ? <section aria-labelledby="migration-import-title" className="min-w-0">
      <p className="eyebrow">{t`Target deployment`}</p>
      <h3 className="title-section" id="migration-import-title">{t`Import and verify target`}</h3>
      <p className="mt-2 text-sm text-ink">{t`Upload the encrypted archive (age format) and bind it to the digest shown on the source export. Materialization creates an IMPORTING space; it is not live until separately activated.`}</p>
      <div className="mt-3 grid gap-3 @xl:grid-cols-2">
        <label className="text-sm text-ink">{t`Encrypted archive`}<input className="desk-input mt-1 w-full" type="file" onChange={(event) => setArchive(event.target.files?.[0] ?? null)} /></label>
        <label className="text-sm text-ink">{t`Source archive digest`}<input className="desk-input mt-1 w-full code-text" value={digest} onChange={(event) => setDigest(event.target.value)} /></label>
      </div>
      <button className="desk-button-primary mt-3" type="button" disabled={!archive || !digest.trim() || create.isPending} onClick={() => {
        if (archive) create.mutate({ file: archive, sourceArchiveDigest: digest.trim() }, { onSuccess: sent });
      }}>
        {create.isPending ? <><BoxArt size={16} mono />{t`Uploading encrypted archive…`}</> : t`Create target import`}
      </button>
      <ErrorText error={create.error} field="source_archive_digest" />
      </section> : null}
      {active && imports.isLoading ? <LogoLoader label={t`Loading import jobs…`} size={48} className="min-h-16 py-3" /> : null}
      {active ? <ErrorText error={imports.error} /> : null}
      <div className="grid gap-4">
        {(imports.data ?? []).map((job) => (
          <ImportJobCard job={job} key={job.id} drivingUpload={activeJobId === job.id} pairing={pairings.find((item) => item.migration_id === job.id)} active={active} phase={phase} />
        ))}
        {active && phase === "cutover" && imports.data ? pairings.filter((pairing) => pairing.target_here && !pairing.activated_here && !imports.data.some((job) => job.id === pairing.migration_id))
          .map((pairing) => <PairingAbortReceipt key={pairing.id} pairing={pairing} />) : null}
      </div>
    </>
  );
}

function ImportJobCard({ job: listedJob, pairing, drivingUpload, active, phase }: { job: ImportJob; pairing?: Pairing; drivingUpload: boolean; active: boolean; phase: "import" | "verify" | "cutover" }) {
  const client = useQueryClient();
  const [confirmCutover, confirmation] = useMigrationConfirmation();
  const [targetName, setTargetName] = useState("");
  const [targetSlug, setTargetSlug] = useState("");
  const [reviewedIdentities, setReviewedIdentities] = useState(false);
  const [sourceReceiptText, setSourceReceiptText] = useState("");
  const namesSent = useUnsavedForm([targetName, targetSlug]);
  const receiptSent = useUnsavedForm(sourceReceiptText);
  const detail = useQuery({
    queryKey: tenantMigrationKeys.import(listedJob.id),
    queryFn: () => getImport(listedJob.id),
    refetchInterval: (query) => importRunning((query.state.data as ImportJob | undefined) ?? listedJob) ? 1500 : false,
  });
  const job = detail.data ?? listedJob;
  const sourceReceipt = parseReceipt(sourceReceiptText);
  const tenantName = targetName.trim() || job.source_makerspace_name || t`imported tenant`;
  const verification = useQuery({
    queryKey: tenantMigrationKeys.verification(job.id),
    queryFn: () => getVerification(job.id),
    enabled: job.status === "completed",
    retry: false,
  });
  const refreshJob = (next?: ImportJob) => {
    if (next) client.setQueryData(tenantMigrationKeys.import(job.id), next);
    client.invalidateQueries({ queryKey: tenantMigrationKeys.imports });
    client.invalidateQueries({ queryKey: tenantMigrationKeys.import(job.id) });
  };
  const run = useMutation({
    mutationFn: () => runImport(job.id, {
      target_identity: {
        ...(targetName.trim() ? { name: targetName.trim() } : {}),
        ...(targetSlug.trim() ? { slug: targetSlug.trim() } : {}),
      },
    }),
    onSuccess: refreshJob,
  });
  const activate = useMutation({
    mutationFn: (receipt: ReceiptEnvelope) => activateTarget(job.id, pairing!.id, { receipt }),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: tenantMigrationKeys.imports }),
        client.invalidateQueries({ queryKey: tenantMigrationKeys.import(job.id) }),
        client.invalidateQueries({ queryKey: tenantMigrationKeys.verification(job.id) }),
        client.invalidateQueries({ queryKey: ["staff", "makerspaces"] }),
      ]);
    },
  });
  const abort = useMutation({
    mutationFn: () => abortTarget(job.id, pairing!.id),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: tenantMigrationKeys.pairings }),
        client.invalidateQueries({ queryKey: tenantMigrationKeys.imports }),
        client.invalidateQueries({ queryKey: tenantMigrationKeys.import(job.id) }),
        client.invalidateQueries({ queryKey: ["staff", "makerspaces"] }),
      ]);
    },
  });
  const abortSigned = Boolean(pairing?.abort_signed) || (phase === "cutover" && Boolean(pairing) && job.target_lifecycle_state === "aborted");
  const storedReceipt = useMutation({ mutationFn: () => getTargetReceipt(job.id, pairing!.id) });
  // This server learns that the old one retired the space only from the receipt somebody pastes here.
  const retiredThere = sourceReceipt?.payload.operation === "source_cutover" && sourceReceipt.payload.migration_id === job.id;
  const cutoverPending = activate.isPending || abort.isPending;
  const importFinalizing = job.status === "materializing" || job.status === "finalizing";
  const lifecycle = job.target_lifecycle_state?.toUpperCase()
    ?? (importFinalizing ? "IMPORTING" : (job.status ?? "pending").toUpperCase());
  const tone: "success" | "danger" | "warn" = lifecycle === "ACTIVE" ? "success" : lifecycle === "ABORTED" || job.status === "failed" ? "danger" : "warn";

  return (
    <>
    {active ? <article className="rounded-md border border-line bg-surface p-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-ink">{job.source_makerspace_name || t`Pending archive inspection`}</p>
          <p className="mt-1 tabular-nums text-xs text-muted">{t`Import ${ph({ jobId: job.id })}`}</p>
        </div>
        <StatusPill tone={tone}>{importStateLabel(lifecycle)}</StatusPill>
      </div>
      {job.status === "pending" ? <p className="mt-2 text-sm text-warn-ink">{t`Decrypting and verifying the encrypted archive in the background. Identity decisions appear when it finishes.`}</p> : null}
      {job.status === "uploading" ? <ImportUploadResume job={job} driving={drivingUpload} /> : null}
      {lifecycle === "IMPORTING" && job.status === "failed" ? <p className="mt-2 text-sm text-danger">{t`The import stopped before it finished, so this space cannot be used yet. On this server, run import_portable_tenant_dump again with the same archive and --retry ${ph({ jobId: job.id })}. The source space is not affected.`}</p> : null}
      {lifecycle === "IMPORTING" && job.status !== "failed" ? <p className="mt-2 text-sm text-warn-ink">{importFinalizing ? t`Import finalization is still running. The space is not active.` : t`Copied and checked, but not switched on yet. Nobody can use this space until you activate it.`}</p> : null}
      {lifecycle === "ACTIVE" ? <p className="mt-2 text-sm text-success-ink">{t`The space is active here. The receipt from the old server was used.`}</p> : null}
      {lifecycle === "ABORTED" ? <p className="mt-2 text-sm text-danger">{t`This import was stopped for good. Take its signed abort receipt to the old server to recover the archived space.`}</p> : null}
      {job.failure_detail ? <p className="mt-2 text-sm text-danger" role="alert">{job.failure_detail}</p> : null}
      <ErrorText error={detail.error} />
      <p className="mt-2 text-xs text-muted">{job.source_retention_notice}</p>
      {job.source_deployment_identity && typeof job.source_deployment_identity === "object" ? (
        <div className="mt-2"><p className="text-xs font-semibold text-ink">{t`Archived source deployment identity`}</p><SourceIdentity identity={job.source_deployment_identity as Record<string, unknown>} /></div>
      ) : null}

      {phase !== "import" && job.status === "completed" ? (
        <VerificationReportView report={verification.data} loading={verification.isLoading} error={verification.error} />
      ) : null}
      {phase === "cutover" && job.status === "completed" && pairing && lifecycle === "IMPORTING" ? (
        <div className="mt-3 rounded-md border border-danger-line bg-panel p-3">
          <h4 className="title-section">{t`One-way target switch-over`}</h4>
          <p className="mt-1 text-sm text-ink">{t`Activation and abort are mutually exclusive. Activation cannot be undone from this screen.`}</p>
          <label className="mt-2 block text-sm text-ink">{t`Source switch-over receipt`}<textarea className="desk-input mt-1 min-h-28 w-full code-text text-base md:text-xs" value={sourceReceiptText} onChange={(event) => setSourceReceiptText(event.target.value)} /></label>
          <DangerZone title={t`Activate target ${tenantName}`} consequence={t`Activation consumes the source switch-over receipt and cannot be undone from this screen.`}
            action={{ label: t`Activate target ${tenantName}`, disabled: !sourceReceipt || !verification.data || cutoverPending, disabledReason: t`Add a valid source receipt and wait for verification before activating.`, pending: activate.isPending, pendingLabel: t`Activating target…`,
              onClick: () => { if (sourceReceipt) confirmCutover({ title: t`Activate target ${tenantName}`, name: tenantName, consequence: t`This target switch-over cannot be undone from this screen.`, onConfirm: () => activate.mutate(sourceReceipt, { onSuccess: receiptSent }) }); } }} />
          <StopForGood tenantName={tenantName} retired={retiredThere} disabled={cutoverPending && !abort.isPending} pending={abort.isPending} confirm={confirmCutover} onStop={() => abort.mutate()} />
        </div>
      ) : null}
      {pairing && !abortSigned && canStopForGood(job, phase)
        ? <StopForGood tenantName={tenantName} pending={abort.isPending} confirm={confirmCutover} onStop={() => abort.mutate()} /> : null}
      {job.status === "completed" && !pairing ? <p className="mt-3 text-sm text-warn-ink">{t`Link the matching server pairing before switch-over actions become available.`}</p> : null}
      <ErrorText error={activate.error ?? abort.error ?? storedReceipt.error} field="receipt" />
      {confirmation}
      <AbortReceiptOutput receipt={abort.data?.receipt ?? storedReceipt.data?.receipt} jobId={job.id} />
      {/* The stored receipt, so a reload never loses it. Reading it aborts nothing (screens-01b-r2 F3). */}
      {abortSigned && !abort.data && !storedReceipt.data ? <button className="desk-button mt-3" type="button"
        disabled={storedReceipt.isPending} onClick={() => storedReceipt.mutate()}>{storedReceipt.isPending ? t`Getting the receipt…` : t`Show the abort receipt again`}</button> : null}
      {phase === "cutover" && lifecycle === "ABORTED" && verification.data ? <AbortedImportPurge spaceId={verification.data.target_makerspace_id} /> : null}
    </article> : null}
    {/* Materialising attests to these decisions, so the verify step shows them right above it. */}
    <TenantMigrationIdentityDecisions job={job} active={active && phase !== "cutover" && (job.status === "awaiting_identity" || job.status === "ready")} />
    {active && phase === "verify" && job.status === "ready" ? (
      <div className="mt-3 rounded-md border border-line bg-bg p-3">
        <h4 className="title-section">{t`Materialize target`}</h4>
        <div className="mt-2 grid gap-3 @xl:grid-cols-2">
          <label className="text-sm text-ink">{t`Target space name (optional)`}<input className="desk-input mt-1 w-full" value={targetName} onChange={(event) => setTargetName(event.target.value)} /></label>
          <label className="text-sm text-ink">{t`Target space slug (optional)`}<input className="desk-input mt-1 w-full" value={targetSlug} onChange={(event) => setTargetSlug(event.target.value)} /></label>
        </div>
        <label className="mt-2 flex min-h-11 items-center gap-2 text-sm text-ink">
          <input className="h-5 w-5 accent-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" type="checkbox" checked={reviewedIdentities} onChange={(event) => setReviewedIdentities(event.target.checked)} />
          {t`I reviewed every per-person identity decision shown above or in its prior review record.`}</label>
        <button className="desk-button-primary mt-3" type="button" disabled={!reviewedIdentities || run.isPending} onClick={() => run.mutate(undefined, { onSuccess: namesSent })}>{run.isPending ? <><BoxArt size={16} mono />{t`Starting materialization…`}</> : t`Run reviewed import`}</button>
        <ErrorText error={run.error} field="target_identity" />
      </div>
    ) : null}
    </>
  );
}

/** One action and one name for it, whether or not the import created a space: the old server's screen names it too. */
function StopForGood({ tenantName, retired = false, pending, disabled = false, confirm, onStop }: { tenantName: string; retired?: boolean; pending: boolean; disabled?: boolean; confirm: ReturnType<typeof useMigrationConfirmation>[0]; onStop: () => void }) {
  const title = t`Stop the import of ${tenantName} for good`;
  return <DangerZone title={title} consequence={t`It can then never be finished here, and this server signs an abort receipt. The old server can open the space again with it, if it still has the space.`}
    action={{ label: title, disabled, disabledReason: t`Wait for the current switch-over action.`, pending, pendingLabel: t`Stopping the import…`,
      onClick: () => confirm({ title, name: tenantName, check: t`The old server still has the space, open or archived, or nobody needs it any more.`,
        consequence: `${retired ? `${t`The old server already archived this space, and may have deleted it since.`} ` : ""}${t`Anything already copied here is deleted. This may be the only copy: first make sure that the old server still has the space. Then take the receipt there.`}`, onConfirm: onStop }) }} />;
}

function VerificationReportView({ report, loading, error }: { report?: VerificationReport; loading: boolean; error: unknown }) {
  // Deleted there, or a kind that never travels: the archive cannot say which.
  const missing = report?.deleted_record_references ?? [];
  const notInArchive = missing.reduce((sum, row) => sum + row.count, 0);
  return (
    <section className="mt-3 rounded-md border border-line bg-accent-soft p-3" aria-label={t`Import verification report`}>
      <h4 className="title-section">{t`Verification report`}</h4>
      {loading ? <LogoLoader label={t`Loading the persisted verification report…`} size={48} className="min-h-16 py-3" /> : null}
      <ErrorText error={error} />
      {report ? <>
        <p className="mt-2 text-sm text-ink">{t`Target makerspace ${ph({ targetMakerspaceId: report.target_makerspace_id })} · ${ph({ identitiesLinked: report.identities_linked })} linked · ${ph({ identitiesCreated: report.identities_created })} walk-ins · ${ph({ externalReferencesCreated: report.external_references_created })} external references`}</p>
        <div className="mt-2 grid gap-2 @2xl:grid-cols-3">
          {(["imported", "resolved", "dropped"] as const).map((key) => <div className="rounded border border-line bg-bg p-2" key={key}><p className="eyebrow">{{ imported: t`imported`, resolved: t`resolved`, dropped: t`dropped` }[key]}</p><ReportCounts counts={report[key]} /></div>)}
        </div>
        {notInArchive ? <><p className="mt-2 text-sm text-muted">{plural(ph({ notInArchive }), {
          one: "# reference named a record that was not in the archive, so it leads nowhere here.",
          other: "# references named records that were not in the archive, so they lead nowhere here.",
        })}</p><ReportCounts counts={Object.fromEntries(missing.map(row => [`${row.record} → ${row.deleted_record}`, row.count]))} /></> : null}
        <MoveLeftOutNotes report={report} />
        <StaffRolesLeftOut report={report} />
      </> : null}
    </section>
  );
}

/** backend-B07 r6: people imported without their address, whose staff role did not come along. Read before api.ts has it. */
function StaffRolesLeftOut({ report }: { report: object }) {
  const value: unknown = Reflect.get(report, "staff_roles_left_out");
  const rows = (Array.isArray(value) ? value : []).filter((row): row is Record<string, unknown> => Boolean(row) && typeof row === "object")
    .map(row => ({ person: String(row.source_user_id ?? ""), account: String(row.target_user_id ?? ""), role: String(row.role ?? "") }));
  if (!rows.length) return null;
  return <div className="mt-2 grid gap-1 rounded border border-warn bg-warn-soft p-2 text-sm text-warn-ink">
    <p className="font-semibold">{t`Staff roles left out`}</p>
    <p>{t`These people came in without their address, so their staff roles did not come along. Give them again under Staff if they still need them.`}</p>
    <ul className="grid gap-1">{rows.map(row => <li key={`${row.person}-${row.role}`} className="break-words">
      {t`Person ${ph({ person: row.person })}, account ${ph({ account: row.account })} here: ${ph({ role: row.role })}`}</li>)}</ul>
  </div>;
}

function importRunning(job: ImportJob) {
  return job.status === "pending" || job.status === "materializing" || job.status === "finalizing";
}

/** A failed or given-up import offers it on every step; one that still waits only at the switch-over. */
function canStopForGood(job: ImportJob, phase: "import" | "verify" | "cutover") {
  if (job.target_lifecycle_state === "active" || job.target_lifecycle_state === "aborted") return false;
  if (job.status === "failed" || job.status === "abandoned") return true;
  return phase === "cutover" && ["uploading", "pending", "awaiting_identity", "ready"].includes(job.status ?? "pending");
}

/** Import states in words; one this screen does not know stays readable. */
function importStateLabel(state: string) {
  return ({ UPLOADING: t`Uploading`, PENDING: t`Waiting to start`, AWAITING_IDENTITY: t`Waiting for your decisions`,
    READY: t`Ready to import`, IMPORTING: t`Importing`, COMPLETED: t`Imported`, FAILED: t`Failed`, ABANDONED: t`Given up`, ACTIVE: t`Active`, ABORTED: t`Aborted` } as Record<string, string>)[state]
    ?? state.toLowerCase().replace(/_/g, " ");
}

/** The two values an operator compares with the other server; the key itself is on the pairing step. */
function SourceIdentity({ identity }: { identity: Record<string, unknown> }) {
  return <p className="mt-1 break-all text-xs text-muted">{t`Server ${ph({ deploymentId: String(identity.deployment_id ?? "") })} · fingerprint ${ph({ fingerprint: String(identity.fingerprint ?? "") })}`}</p>;
}

/** One line per record type. Nested detail stays as text: it is support evidence, not something to act on. */
function ReportCounts({ counts }: { counts: unknown }) {
  const rows = counts && typeof counts === "object" ? Object.entries(counts) : [];
  if (!rows.length) return <p className="mt-1 text-xs text-muted">{t`None`}</p>;
  return <dl className="mt-1 grid gap-1 text-xs text-muted">{rows.map(([name, value]) => <div key={name} className="flex justify-between gap-3">
    <dt className="min-w-0 break-words">{name}</dt><dd className="min-w-0 break-all tabular-nums">{value && typeof value === "object" ? JSON.stringify(value) : String(value)}</dd></div>)}</dl>;
}
