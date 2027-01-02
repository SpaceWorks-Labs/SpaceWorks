import { ph, t } from "@lingui/core/macro";
import { Callout } from "../../components/ui";
import { formatLocale } from "../../lib/format";
import { formatMoney } from "../../lib/money";
import type { RestoreBlock, SharedDesign, SpaceRestore, SpaceRestorePreview as Preview, Withdrawn } from "./spaceRestoreApi";

type Named = { label: string; name?: string };

/** A preview made before the server sent names shows the record type's code. */
const typeName = (row: Named) => row.name || row.label;

const total = (counts?: Record<string, number>) => Object.values(counts ?? {}).reduce((sum, count) => sum + count, 0);

/** One row that stops the restore: what it is and what to do about it. */
export function blockReason(row: RestoreBlock): string {
  if (row.reason === "staff_after_restore_point")
    return t`${ph({ username: row.username || row.pk })} got a staff role after the restore point. Remove that role first.`;
  const record = `${row.model_name || row.model} #${row.pk}`;
  const target = row.references_name || row.references;
  if (row.reason === "target_deleted")
    return t`${ph({ record })} is in the backup but needs a record that was deleted since (${ph({ target })}).`;
  if (row.reason === "other_space")
    return t`${ph({ record })} belongs to another space and points at a record this restore removes (${ph({ target })}).`;
  if (row.reason === "loan_context")
    return t`${ph({ record })} links a loan to an event registration that it would no longer match. Change or remove that link first.`;
  if (row.reason === "value_taken")
    return t`${ph({ record })} is in the backup, but its ${ph({ field: row.field })} is used by another record now.`;
  if (row.reason === "append_only")
    return t`${ph({ record })} is a permanent record and points at a record this restore removes (${ph({ target })}).`;
  return t`${ph({ record })} cannot stay without a record this restore removes (${ph({ target })}).`;
}

/** Says of each design the organization shares that the restore does not roll it back. */
export function SharedDesignsKept({ designs }: { designs?: SharedDesign[] }) {
  return <>{designs?.map((row, index) => <p key={index} className="break-words">{t({
    id: "spaceRestore.sharedCardDesignKept",
    message: `The member card design ${ph({ name: row.name })} is shared by ${ph({ organization: row.organization })}. The restore leaves it as it is today, and the member cards of its spaces keep using it.`,
  })}</p>)}</>;
}

/** What people withdrew, left or gave up since the backup. A count per type: who it was is nobody's business here. */
export function WithdrawalsKept({ rows }: { rows?: Withdrawn[] }) {
  return rows?.length ? <div><p>{t`Removed, switched off or withdrawn by people after the backup. It stays so. Memberships that people left and event places that they gave up by themselves count here too:`}</p>
    <ul className="grid list-disc gap-1 ps-5">{rows.map(row => <li key={row.label} className="break-words tabular-nums">{typeName(row)}: {row.count}</li>)}</ul></div> : null;
}

const paymentAccounts = (): Record<string, string> => ({ stripe: t`Stripe`, razorpay: t`Razorpay`, connect: t`Stripe Connect` });

/** Kept payments whose order, term or payout goes or rolls back: shown before the restore, and again after it. */
export function PaymentsWithoutSubject({ payments }: { payments?: Preview["payments_without_subject"] }) {
  return <>
    {payments?.count ? <details open><summary className="min-h-11 cursor-pointer py-2">{t`Payments that lose what they were for: ${ph({ paymentCount: payments.count })}`}</summary>
      <p className="text-muted">{t`The money records stay. Check each one after the restore.`}</p>
      <p className="font-semibold">{t`These people are not told automatically. Contact each one, and refund them where needed.`}</p>
      <ul className="grid gap-1">{payments.rows.map((row, index) => <li key={index} className="break-words tabular-nums">
        {[row.kind, row.name, row.person].filter(Boolean).join(" · ")} · {formatMoney(row.amount, row.currency)} · {row.outcome === "removed"
          ? t`removed by the restore` : row.outcome === "refunded"
            ? t`was refunded, or has a refund waiting, and comes back as paid` : t`goes back to how it was before the payment`}</li>)}</ul></details> : null}
  </>;
}

/** Records that go because what they belong to goes. Nothing is deleted that is not named. */
export function AlsoDeleted({ rows }: { rows?: Preview["also_deleted"] }) {
  return rows?.length ? <div><p>{t`Also deleted, because they belong to records that go:`}</p>
    <ul className="grid list-disc gap-1 ps-5">{rows.map(row => <li key={row.label} className="break-words tabular-nums">{typeName(row)}: {row.count}</li>)}</ul></div> : null;
}

/** Files the restore would go on without, and the records that lose them. */
function MissingFiles({ files }: { files?: Preview["damaged_files"] }) {
  return files?.count ? <div>
    <Callout size="inline" tone="danger" lead={t`Files that would be missing after this restore: ${ph({ damagedCount: files.count })}`}
      body={t`They are damaged or missing in the backup, and the storage has no intact copy. These records lose them:`} />
    <ul className="grid list-disc gap-1 ps-5">{files.records?.map(row => <li key={row.label} className="break-words tabular-nums">{typeName(row)}: {row.count} ({row.first.join(", ")})</li>)}</ul></div> : null;
}

/** What a restore would keep, lose, clear or refuse, with the names of what is affected. */
export function SpaceRestorePreview({ op }: { op: SpaceRestore }) {
  const { preview } = op;
  const cleared = total(preview.archive_references_cleared);
  const skipped = total(preview.archive_rows_skipped);
  const hidden = (preview.blocking_count ?? 0) - (preview.blocking?.length ?? 0);
  return <>
    {op.blocked ? <Callout size="inline" tone="danger" lead={t`This restore is blocked.`} body={t`Resolve these first, then make a new preview:`} /> : null}
    {op.blocked && preview.blocking?.length ? <ul className="grid list-disc gap-1 ps-5">
      {preview.blocking.map(row => <li key={`${row.model}-${row.pk}-${row.field}`} className="break-words">{blockReason(row)}</li>)}
      {hidden > 0 ? <li>{t`More that are not shown: ${ph({ hidden })}`}</li> : null}</ul> : null}
    <MissingFiles files={preview.damaged_files} />
    {preview.stations_to_set_up ? <Callout size="inline" tone="warn" lead={t`Station devices (kiosk, check-in) of this space must be set up again afterwards.`} body={t`Stations: ${ph({ stationCount: preview.stations_to_set_up })}. Give each one a new station link and PIN.`} /> : null}
    {preview.no_manager_left ? <Callout size="inline" tone="warn" lead={t`After this restore nobody can manage the whole space.`} body={t`The managers in the backup have left since, have no working account any more, or are limited to a part of the space. Name a Space Manager right after the restore, with Transfer ownership in the space's platform controls.`} /> : null}
    {preview.payment_accounts_changed?.length ? <Callout size="inline" tone="warn" lead={t`This restore changes where online payments go.`} body={t`The payment account or keys go back to those in the backup for: ${ph({ providers: preview.payment_accounts_changed.map(key => paymentAccounts()[key] ?? key).join(", ") })}. The people who manage payments are told.`} /> : null}
    <PaymentsWithoutSubject payments={preview.payments_without_subject} />
    <AlsoDeleted rows={preview.also_deleted} />
    <SharedDesignsKept designs={preview.shared_card_designs_kept} />
    {preview.seats_reopened ? <p>{t`Paid event places without their registration, open to be filled again: ${ph({ seats: preview.seats_reopened })}.`}</p> : null}
    {preview.variants_unlinked?.length ? <div><p>{t`Shop items that lose their stock link, because the stock is newer than the backup:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.variants_unlinked.map(row => <li key={row.pk} className="break-words">{row.held
        ? t`${ph({ name: row.name })} (${ph({ held: row.held })} held in open checkouts are released)` : row.name}</li>)}</ul></div> : null}
    {preview.shop_sales_reapplied?.length ? <div><p>{t`Stock counts corrected for shop sales after the backup:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.shop_sales_reapplied.map(row => <li key={row.pk} className="break-words tabular-nums">{row.missing
        ? t`${ph({ name: row.name })}: ${ph({ backup: row.backup })} in the backup → ${ph({ after: row.after })}. Sold but not in the backup's count: ${ph({ missing: row.missing })}`
        : t`${ph({ name: row.name })}: ${ph({ backup: row.backup })} in the backup → ${ph({ after: row.after })}`}</li>)}</ul></div> : null}
    {preview.shop_counts_to_check?.length ? <div><p>{t`Shop items whose stock link changed after the backup. Their later sales are not taken off; count this stock by hand:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.shop_counts_to_check.map(row => <li key={row.pk} className="break-words">{row.name}: {row.items.join(", ")}</li>)}</ul></div> : null}
    {preview.tickets_cancelled?.length ? <div><p>{t`Ended after the backup with their money given back or a refund waiting. They stay ended, and nobody is told or refunded again:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.tickets_cancelled.map(row => <li key={`${row.kind}-${row.pk}`} className="break-words">{[row.kind, row.name, row.person || `#${row.pk}`].filter(Boolean).join(" · ")}</li>)}</ul></div> : null}
    <WithdrawalsKept rows={preview.withdrawals_kept} />
    {preview.withdrawals_kept ? <p>{t`Answers that people changed themselves after the backup stay as they are now. For hackathon projects, event feedback and quizzes nothing shows who changed an answer, so those come back as in the backup.`}</p> : null}
    {preview.promo_uses_kept?.length ? <div><p>{t`Promo codes that keep their present number of uses. Raise the limit if uses by registrations this restore removes should be free again:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.promo_uses_kept.map(row => <li key={row.pk} className="break-words tabular-nums">{t`${ph({ name: row.name })}: ${ph({ uses: row.uses })} of ${ph({ limit: row.limit })} used (${ph({ backup: row.backup })} in the backup)`}</li>)}</ul></div> : null}
    {preview.broadcasts_cancelled?.length ? <div><p>{t`Messages that may already have been sent come back as cancelled. Write a new one if somebody still has to get it:`}</p>
      <ul className="grid list-disc gap-1 ps-5">{preview.broadcasts_cancelled.map(row => <li key={`${row.pk}-${row.name}`} className="break-words">{[row.name || `#${row.pk}`, row.written_at && new Date(row.written_at).toLocaleString(formatLocale())].filter(Boolean).join(" · ")}</li>)}</ul></div> : null}
    {cleared || skipped ? <p>{t`Records in the backup that needed something deleted since: ${ph({ cleared })} come back without that link, ${ph({ skipped })} do not come back.`}</p> : null}
    {preview.not_in_backup?.length ? <Callout size="inline" tone="warn" lead={t`This backup does not contain every record type.`} body={t`It was made before these were backed up, so they stay as they are now: ${ph({ keptTypes: preview.not_in_backup.map(typeName).join(", ") })}.`} /> : null}
    {preview.money_kept?.length ? <details><summary className="min-h-11 cursor-pointer py-2">{t`Money records kept as they are now`}</summary>
      <ul className="grid gap-1">{preview.money_kept.map(row =>
        <li key={row.label} className="tabular-nums">{row.returned
          ? t`${ph({ label: typeName(row) })}: ${ph({ live: row.live })} kept, ${ph({ returned: row.returned })} missing ones come back`
          : t`${ph({ label: typeName(row) })}: ${ph({ live: row.live })} kept`}</li>)}</ul></details> : null}
    <details><summary className="min-h-11 cursor-pointer py-2">{t`What changes, by record type`}</summary>
      <ul className="grid gap-1">{preview.models?.filter(row => row.removed || row.added).map(row =>
        <li key={row.label} className="tabular-nums">{t`${ph({ label: typeName(row) })}: ${ph({ live: row.live })} now → ${ph({ archived: row.archived })}`}</li>)}</ul></details>
  </>;
}
