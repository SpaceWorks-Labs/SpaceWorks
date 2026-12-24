import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { CollapsibleSection, EmptyState, ErrorText, ListRow, Pagination, RelativeTime, StatusPill, type Tone } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog, actionErrorText } from "./ActionDialog";
import { AnnouncementForm } from "./AnnouncementForm";
import { severityLabels, useAnnouncements, useCancelAnnouncement, useRetryAnnouncementEmail, type Announcement } from "./announcementsApi";
import { formatNumber } from "../../../lib/format";
import { PAGE_SIZE } from "./spacesApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const STATUS = (): Record<Announcement["status"], [string, Tone]> => ({
  scheduled: [t`Scheduled`, "info"], live: [t`Live`, "success"], ended: [t`Ended`, "neutral"], cancelled: [t`Cancelled`, "neutral"],
});

function CancelDialog({ row, onClose }: { row: Announcement; onClose: () => void }) {
  const cancel = useCancelAnnouncement();
  return <ActionDialog title={t`Cancel this announcement`} confirmLabel={t`Cancel announcement`} tone="danger" pending={cancel.isPending}
    error={cancel.error} onCancel={onClose} message={t`"${ph({ title: row.title })}" stops showing right away. Emails already sent cannot be recalled.`}
    onSubmit={() => cancel.mutate(row.id, { onSuccess: () => { toast(t`Announcement cancelled.`); onClose(); } })} />;
}

function audience(row: Announcement) {
  if (row.audience === "all_spaces") return t`Every space`;
  return row.makerspaces.map(space => space.name).join(", ") || t`Selected spaces`;
}

/** The optional email and member-visibility notes, each after a separator. */
function extras(row: Announcement) {
  const failed = row.email_failed_count ?? 0;
  const notes = [
    row.email_skipped_at ? t`email skipped` : row.email_sent_at || failed > 0
      ? t`emailed to ${ph({ emailRecipientCount: formatNumber(row.email_recipient_count) })}` : row.send_email ? t`email pending` : "",
    failed > 0 && !row.email_skipped_at ? plural(failed, {
      one: "email failed for # recipient",
      other: "email failed for # recipients",
    }) : "",
    row.show_to_members ? t`members see it` : ""];
  return notes.filter(Boolean).map(note => ` · ${note}`).join("");
}

function RetryEmail({ row }: { row: Announcement }) {
  const retry = useRetryAnnouncementEmail();
  return <div className="grid gap-2">
    <button type="button" className="desk-button" disabled={retry.isPending} aria-label={t`Retry failed email for ${ph({ title: row.title })}`}
      onClick={() => retry.mutate(row.id)}>{t`Retry failed email`}</button>
    {retry.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Email retry requested.`}</LiveStatus> : null}
    {retry.isError ? <ErrorText message={actionErrorText(retry.error)} /> : null}
  </div>;
}

/** Platform announcements: compose one, see what is live or scheduled, cancel one. */
export function AnnouncementsSection() {
  const [page, setPage] = useState(1);
  const [cancelling, setCancelling] = useState<Announcement | null>(null);
  const [composing, setComposing] = useState(false);
  const list = useAnnouncements(page);
  useStepBackPage(list, page, setPage);
  const rows = list.data?.results ?? [];
  return <div className="grid gap-4">
    <CollapsibleSection title={t`New announcement`} open={composing} onToggle={() => setComposing(!composing)}><AnnouncementForm /></CollapsibleSection>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`announcements`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={t`No announcements yet.`} />
      : <div className="grid gap-3">{rows.map(row => <ListRow key={row.id} title={row.title}
        meta={<>{t`${ph({ severityLabel: severityLabels()[row.severity] ?? row.severity })} · ${ph({ audience: audience(row) })}`} · <Trans>starts <RelativeTime date={row.starts_at} inline exact /></Trans>
          {row.ends_at ? <> · <Trans>ends <RelativeTime date={row.ends_at} inline exact /></Trans></> : null}
          {extras(row)}</>}
        right={<div className="flex flex-wrap items-center gap-2">
          <StatusPill label={STATUS()[row.status][0]} tone={STATUS()[row.status][1]} />
          {row.status === "live" && !row.email_skipped_at && (row.email_failed_count ?? 0) > 0 ? <RetryEmail row={row} /> : null}
          {row.status === "live" || row.status === "scheduled" ? <button type="button" className="desk-button-danger-outline"
            aria-label={t`Cancel ${ph({ title: row.title })}`} onClick={() => setCancelling(row)}>{t`Cancel…`}</button> : null}
        </div>} />)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching} />
    {cancelling ? <CancelDialog row={cancelling} onClose={() => setCancelling(null)} /> : null}
  </div>;
}
