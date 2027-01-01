import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill, type Tone } from "../../../../components/ui";
import { toast } from "../../../../components/ui/toastStore";
import { ActionDialog } from "../../platformSpaces/ActionDialog";
import { filesMissingLabel, lastCompleteLabel } from "../../backupLabels";
import { PAGE_SIZE } from "../../platformParity/parityRequest";
import { useRehydrate, useUploads, type Destination, type Upload } from "./offsiteApi";
import { LogoLoader } from "../../../../components/LogoLoader";
import { isRetryable } from "../../../../lib/api/errors";
import { useStepBackPage } from "../../../../lib/useStepBackPage";

const STATES = (): Record<string, [string, Tone]> => ({
  pending: [t`Pending`, "neutral"], uploading: [t`Uploading`, "info"], bytes_verified: [t`Verified copy`, "success"],
  suspect: [t`Failed its last check`, "danger"], abandoned: [t`Abandoned`, "warn"], deleted: [t`Deleted by retention`, "neutral"],
});

/** Offsite error codes (backup offsite_client): ours by name, the bucket's own as `s3_<Code>`; unknown codes show raw. */
export function offsiteErrorLabel(code: string): string {
  const labels: Record<string, string> = {
    upload_failed: t`upload failed`, index_upload_failed: t`index upload failed`, read_back_failed: t`read-back failed`,
    read_failed: t`read failed`, delete_failed: t`delete failed`, probe_write_failed: t`test write failed`,
    probe_delete_failed: t`test delete failed`, index_read_failed: t`index read failed`, index_invalid: t`index unreadable`,
    client_unavailable: t`storage client unavailable`, credentials_unreadable: t`stored keys unreadable`,
    credentials_missing: t`keys missing`, digest_mismatch: t`copy does not match its digest`,
    source_digest_mismatch: t`backup does not match its digest`, reverify_digest_mismatch: t`copy changed since it was verified`,
    source_unavailable: t`backup unavailable`, unexpected_error: t`unexpected error`,
    s3_AccessDenied: t`access denied by the bucket`, s3_NoSuchBucket: t`bucket not found`,
    s3_InvalidAccessKeyId: t`access key not recognised`, s3_SignatureDoesNotMatch: t`secret key does not match`,
  };
  if (labels[code]) return labels[code];
  const storageCode = code.startsWith("s3_") ? code.slice(3) : "";
  return storageCode ? t`storage error ${storageCode}` : code;
}

/** "verified <when>" / "uploaded <when>" / "N attempts", then " · expires <when>"; relative times stay elements. */
function UploadMeta({ upload }: { upload: Upload }) {
  const expires = upload.expires_at ? <RelativeTime date={upload.expires_at} inline exact /> : null;
  const verified = upload.verified_at ? <RelativeTime date={upload.verified_at} inline exact /> : null;
  const uploaded = upload.uploaded_at ? <RelativeTime date={upload.uploaded_at} inline exact /> : null;
  return <>{verified ? <Trans>verified {verified}</Trans> : uploaded ? <Trans>uploaded {uploaded}</Trans>
    : plural(ph({ attempts: upload.attempts }), { one: "# attempt", other: "# attempts" })}
    {expires ? <Trans> · expires {expires}</Trans> : null}
    {upload.last_error_code ? ` · ${offsiteErrorLabel(upload.last_error_code)}` : ""}
    {upload.last_complete_until ? <span className="mt-1 block">{lastCompleteLabel(upload.last_complete_until)}</span> : null}</>;
}

/** Says when the copied backup lacks files. */
function CopyFilesPill({ upload }: { upload: Upload }) {
  if (upload.state === "deleted" || upload.state === "abandoned") return null;
  return upload.files_missing ? <StatusPill label={filesMissingLabel(upload.files_missing)} tone="warn" /> : null;
}

function RehydrateDialog({ upload, destination, onClose }: { upload: Upload; destination: Destination; onClose: () => void }) {
  const rehydrate = useRehydrate();
  return <ActionDialog title={t`Restore the primary copy`} confirmLabel={t`Restore primary copy`} pending={rehydrate.isPending}
    error={rehydrate.error} onCancel={onClose}
    message={t`Copies this verified offsite copy back to the backup store, for an archive whose primary bytes are missing. It changes no live data; restore the space or platform from the archive afterwards.`}
    onSubmit={() => rehydrate.mutate({ archiveId: upload.archive_id_snapshot, destination: destination.id },
      { onSuccess: () => { toast(t`Restore of the primary copy started.`); onClose(); } })} />;
}

/** One destination's upload journal: what was copied, verified, abandoned or expired. */
export function OffsiteUploads({ destination }: { destination: Destination }) {
  const [page, setPage] = useState(1);
  const [restoring, setRestoring] = useState<Upload | null>(null);
  const list = useUploads(destination.id, page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  if (list.isLoading) return <LogoLoader size={48} className="min-h-20 py-3" />;
  if (list.isError) return <ErrorText resource={t`offsite uploads`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />;
  return <div className="grid gap-3">
    {!rows.length ? <EmptyState message={t`Nothing has been copied here yet. New backups are pushed on the schedule, or press Push now.`} />
      : rows.map(upload => {
        const [label, tone] = STATES()[upload.state] ?? [upload.state, "neutral"];
        const scope = upload.scope_snapshot === "makerspace" && upload.makerspace_id_snapshot ? t`Space #${ph({ makerspaceIdSnapshot: upload.makerspace_id_snapshot })}` : t`Whole platform`;
        return <ListRow key={upload.id} title={`${scope} · ${upload.archive_id_snapshot.slice(0, 8)}`}
          meta={<UploadMeta upload={upload} />}
          right={<div className="flex flex-wrap items-center gap-2"><StatusPill label={label} tone={tone} /><CopyFilesPill upload={upload} />
            {upload.state === "bytes_verified" && !destination.retired_at ? <button type="button" className="desk-button"
              onClick={() => setRestoring(upload)}>{t`Restore primary…`}</button> : null}</div>} />;
      })}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    {restoring ? <RehydrateDialog upload={restoring} destination={destination} onClose={() => setRestoring(null)} /> : null}
  </div>;
}
