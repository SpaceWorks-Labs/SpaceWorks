import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl, DangerZone } from "../../components/ui";
import { useMigrationConfirmation } from "./MigrationConfirmation";
import type { Query } from "@tanstack/react-query";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  archiveSource,
  createMigrationExport,
  getMigrationExport,
  issueMigrationDownload,
  listDisclosureApprovals,
  listMigrationExports,
  quiesceSource,
  recoverSource,
  tenantMigrationKeys,
  type MigrationExportJob,
  type Pairing,
  type ReceiptEnvelope,
} from "./tenantMigrationApi";
import { getBackupSchedule } from "./spaceRestoreApi";
import { UploadPauseNotice } from "./UploadPauseNotice";
import { useMoveWindowClosed } from "./useMoveWindowClosed";
import { MoveWindowCheckError } from "./MoveWindowCheckError";
import { ReopenPausedSpace } from "./ReopenPausedSpace";
import { freezeLostReason, SourceFreezeStatus, useSourceFreezeRenewal } from "./TenantMigrationFreeze";
import { abortReceiptWords, ErrorText, openDownload, parseReceipt, ReceiptOutput, StatusPill } from "./tenantMigrationUi";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { anyFilled, useUnsavedWork } from "../../lib/unsavedWork";

export function TenantMigrationExports({
  makerspaceId,
  tenantName,
  closureDigest,
  pairings,
  active = true,
  phase = "export",
}: {
  makerspaceId: number;
  tenantName: string;
  closureDigest?: string;
  pairings: Pairing[];
  active?: boolean;
  phase?: "export" | "cutover";
}) {
  const client = useQueryClient();
  const [confirmCutover, confirmation] = useMigrationConfirmation();
  const [approvalId, setApprovalId] = useState("");
  const [recipient, setRecipient] = useState("");
  const [abortReceipts, setAbortReceipts] = useState<Record<string, string>>({});
  useUnsavedWork(Boolean(recipient) || anyFilled(abortReceipts));
  const approvals = useQuery({
    queryKey: tenantMigrationKeys.approvals(makerspaceId),
    queryFn: () => listDisclosureApprovals(makerspaceId),
  });
  const exportsQuery = useQuery({
    queryKey: tenantMigrationKeys.exports(makerspaceId),
    queryFn: () => listMigrationExports(makerspaceId),
  });
  const exportDetails = useQueries({
    queries: (exportsQuery.data ?? []).map((job) => ({
      queryKey: tenantMigrationKeys.export(makerspaceId, job.id),
      queryFn: () => getMigrationExport(makerspaceId, job.id),
      // `useQueries` with a computed array loses per-entry inference in Query v5,
      // so the callback argument is annotated rather than left implicitly `any`.
      refetchInterval: (query: Query) => exportRunning((query.state.data as MigrationExportJob | undefined) ?? job) ? 1500 : false,
    })),
  });
  const schedule = useQuery({ queryKey: ["backup-schedule"], queryFn: getBackupSchedule, enabled: active && phase === "export" });
  const jobs = (exportsQuery.data ?? []).map((job, index) => exportDetails[index]?.data ?? job);
  useSourceFreezeRenewal(makerspaceId, jobs);
  const validApprovals = approvals.data?.filter(
    (item) => !item.revoked_at && item.closure_digest === closureDigest,
  ) ?? [];
  const selectedApproval = approvalId || validApprovals[0]?.id || "";
  const moveWindow = useMoveWindowClosed(makerspaceId, active && phase === "export");
  const createExport = useMutation({
    mutationFn: () => createMigrationExport(makerspaceId, {
      approval_id: selectedApproval,
      target_age_recipient: recipient.trim(),
    }),
    onSuccess: () => { setRecipient(""); return client.invalidateQueries({ queryKey: tenantMigrationKeys.exports(makerspaceId) }); },
    // A refused list is stale here too: read it again so the review above asks for a new approval.
    onError: () => Promise.all([tenantMigrationKeys.closure(makerspaceId), tenantMigrationKeys.approvals(makerspaceId)]
      .map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
  const download = useMutation({
    mutationFn: (jobId: string) => issueMigrationDownload(makerspaceId, jobId),
    onSuccess: ({ url }) => openDownload(url),
  });
  const quiesce = useMutation({
    mutationFn: (jobId: string) => quiesceSource(makerspaceId, jobId),
    onSuccess: (_data, jobId) => {
      client.invalidateQueries({ queryKey: tenantMigrationKeys.exports(makerspaceId) });
      client.invalidateQueries({ queryKey: tenantMigrationKeys.export(makerspaceId, jobId) });
    },
  });
  const archive = useMutation({
    // The archived space leaves the console's list, and this screen with it: the list is refreshed only
    // when the operator says the receipt is saved (screens-01b F1).
    mutationFn: (pairingId: string) => archiveSource(makerspaceId, pairingId),
    onSuccess: () => client.invalidateQueries({ queryKey: tenantMigrationKeys.movedOut }),
  });
  const recover = useMutation({
    mutationFn: ({ pairingId, receipt }: { pairingId: string; receipt: ReceiptEnvelope }) =>
      recoverSource(makerspaceId, pairingId, { receipt }),
    onSuccess: (_result, { pairingId }) => { setAbortReceipts(now => ({ ...now, [pairingId]: "" })); return client.invalidateQueries({ queryKey: ["staff", "makerspaces"] }); },
  });

  if (!active) return null;
  return (
    <section aria-labelledby="migration-export-title" className="min-w-0">
      <p className="eyebrow">{t`Source deployment`}</p>
      <h3 className="title-section" id="migration-export-title">{t`Encrypted migration exports`}</h3>
      <p className="mt-2 text-sm text-ink">
        {t`The new server's encryption key (starts with age1) locks the portable archive so only that one server can open it. Pausing writes freezes changes to ${tenantName}. Archiving the source is a one-way switch-over action from this screen.`}</p>
      <p className="mt-2 text-sm font-semibold text-danger">
        {t`The source space is archived, not deleted, at switch-over. Archives are outside the purge guarantee.`}</p>

      {phase === "export" ? <>
      <div className="mt-4 grid gap-3 @xl:grid-cols-2">
        <label className="text-sm text-ink">
          {t`Approved list of what moves`}<select className="desk-input mt-1 w-full" value={selectedApproval} onChange={(event) => setApprovalId(event.target.value)}>
            {validApprovals.length === 0 ? <option value="">{t`Approve the current list first`}</option> : null}
            {validApprovals.map((approval) => <option key={approval.id} value={approval.id}>{t`${ph({ approvedCount: approval.approved_count })}/${ph({ identityCount: approval.identity_count })} disclosed · ${ph({ approvalId: approval.id })}`}</option>)}
          </select>
        </label>
        <label className="text-sm text-ink">
          {t`The new server's encryption key (starts with age1)`}<input className="desk-input mt-1 w-full code-text" value={recipient} onChange={(event) => setRecipient(event.target.value)} placeholder={t`age1…`} />
        </label>
      </div>
      <div className="mt-3"><UploadPauseNotice minutes={schedule.data?.move_pause_minutes} /></div>
      <div className="mt-3"><ActionControl primary action={{ label: t`Create encrypted migration export`, pending: createExport.isPending, pendingLabel: t`Requesting encrypted export…`,
        disabled: moveWindow.closed || moveWindow.unknown || !selectedApproval || !recipient.trim(),
        disabledReason: moveWindow.error ? t`Couldn't load personal data access. Try again.` : moveWindow.unknown ? t`Loading…` : moveWindow.closed ? t`Open personal data access for this space first. The button is at the top of this page.` : !selectedApproval ? t`Approve the current list first.` : t`Enter the new server's encryption key.`, onClick: () => createExport.mutate() }} /></div>
      <MoveWindowCheckError check={moveWindow} />
      <ErrorText error={createExport.error} field="target_age_recipient" />
      </> : null}

      {exportsQuery.isLoading ? <LogoLoader label={t`Loading migration exports…`} size={48} className="min-h-16 py-3" /> : null}
      <ErrorText error={exportsQuery.error} />
      <div className="mt-4 grid gap-3">
        {jobs.map((job, index) => {
          const freezeLost = freezeLostReason(job);
          const pairing = pairings.find((item) => item.archive_digest === job.archive_digest);
          const abortReceiptText = pairing ? abortReceipts[pairing.id] ?? "" : "";
          const abortReceipt = parseReceipt(abortReceiptText);
          return (
            <article className="rounded-md border border-line bg-surface p-3" key={job.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-semibold text-ink">{t`Export ${ph({ jobId: job.id })}`}</p>
                  <p className="mt-1 break-all code-text text-xs text-muted">{t`Archive digest: `}{job.archive_digest || t`Pending`}</p>
                </div>
                <StatusPill tone={job.status === "failed" ? "danger" : job.status === "available" ? "success" : "warn"}>{job.status ?? "pending"}</StatusPill>
              </div>
              {job.failure_detail ? <p className="mt-2 text-sm text-danger" role="alert">{job.failure_detail}</p> : null}
              <ErrorText error={exportDetails[index]?.error} />
              <p className="mt-2 text-xs text-muted">{job.source_retention_notice}</p>
              <SourceFreezeStatus job={job} tenantName={tenantName} />
              {quiesce.isSuccess && quiesce.variables === job.id ? <LiveStatus className="mt-2 text-sm font-semibold text-danger">{t`Source writes are frozen for this switch-over.`}</LiveStatus> : null}
              {job.status === "available" ? (
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="desk-button" type="button" disabled={download.isPending} onClick={() => download.mutate(job.id)}>{t`Download one-use archive`}</button>
                  {phase === "cutover" ? <div className="w-full">
                    <DangerZone title={t`Pause writes to ${tenantName}`} consequence={t`Freeze source writes before switch-over.`}
                      action={{ label: t`Pause writes to ${tenantName}`, disabled: Boolean(freezeLost), disabledReason: freezeLost, pending: quiesce.isPending, pendingLabel: t`Pausing writes…`,
                        onClick: () => confirmCutover({ title: t`Pause writes to ${tenantName}`, name: tenantName, consequence: t`This freezes source writes before switch-over.`, onConfirm: () => quiesce.mutate(job.id) }) }} />
                    {pairing ? <DangerZone title={t`Archive source ${tenantName}`} consequence={t`This source switch-over cannot be undone from this screen.`}
                      action={{ label: t`Archive source ${tenantName}`, disabled: Boolean(freezeLost), disabledReason: freezeLost, pending: archive.isPending, pendingLabel: t`Archiving source…`,
                        onClick: () => confirmCutover({ title: t`Archive source ${tenantName}`, name: tenantName, consequence: t`Do this only after the new server shows the import as finished and checked. It cannot be undone from this screen.`, onConfirm: () => archive.mutate(pairing.id) }) }} /> : null}
                  </div> : null}                </div>
              ) : null}
              {pairing && phase === "cutover" ? (
                <div className="mt-3 rounded-md border border-line p-3">
                  <p className="text-xs text-muted">{t`Linked pairing `}<span className="tabular-nums">{pairing.id}</span></p>
                  <label className="mt-2 block text-sm text-ink">
                    {abortReceiptWords().label}<textarea className="desk-input mt-1 min-h-24 w-full code-text text-base md:text-xs" value={abortReceiptText} onChange={(event) => setAbortReceipts((current) => ({ ...current, [pairing.id]: event.target.value }))} />
                  </label>
                  <DangerZone title={t`Recover source ${tenantName}`} consequence={abortReceiptWords().consequence}
                    action={{ label: t`Recover source ${tenantName}`, disabled: !abortReceipt, disabledReason: abortReceiptWords().missing, pending: recover.isPending, pendingLabel: t`Recovering source…`,
                      onClick: () => { if (abortReceipt) confirmCutover({ title: t`Recover source ${tenantName}`, name: tenantName, consequence: abortReceiptWords().consequence, onConfirm: () => recover.mutate({ pairingId: pairing.id, receipt: abortReceipt }) }); } }} />
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
      <ErrorText error={download.error ?? quiesce.error ?? archive.error ?? recover.error} field="receipt" />
      <ReceiptOutput label={t`Source switch-over receipt — transfer to target`} receipt={archive.data?.receipt} fileName={`switch-over-receipt-${makerspaceId}.json`} />
      {archive.data?.receipt ? <div className="mt-3 grid justify-items-start gap-2">
        <p className="text-sm text-ink">{t`${ph({ tenantName })} is archived now. Save this receipt and give it to the new server. You can get it again on the platform console: Data & recovery, Moved spaces.`}</p>
        <button className="desk-button-primary" type="button" onClick={() => { void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] }); }}>{t`I saved the receipt`}</button>
      </div> : null}
      {archive.data ? null : <ReopenPausedSpace makerspaceId={makerspaceId} tenantName={tenantName} />}
      {recover.data ? <LiveStatus className="mt-3 text-sm text-success-ink">{recover.data.message}</LiveStatus> : null}
      {confirmation}
    </section>
  );
}

function exportRunning(job: MigrationExportJob) {
  return job.status === "pending" || job.status === "running";
}
