import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, DataTable, IdentityChip } from "../../components/ui";
import { MembershipPagination } from "../staff/MembershipPagination";
import { DEFAULT_PRESETS, presenceApi, presenceKeys, type PresenceRosterRow } from "./api";
import { clockTime, presenceErrorText, presenceStatusLabels } from "./presenceCopy";
import { PresenceRelatedDialog } from "./PresenceRelatedDialog";
import { StaffCheckInDialog } from "./StaffCheckInDialog";
import { RouteLink } from "../../components/ui/RouteLink";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useCrossLink } from "../staff/crossLinks/staffHref";

export type PresenceRosterProps = { makerspaceId: number; presets?: number[] };

/** Staff "present now" list. Scoping is server-side (manage_members through accounts.rbac);
 * staff check-in needs no location — that is the documented alternative to the geofence. */
export function PresenceRoster({ makerspaceId, presets = DEFAULT_PRESETS }: PresenceRosterProps) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [checkInOpen, setCheckInOpen] = useState(false);
  const [related, setRelated] = useState<PresenceRosterRow | null>(null);
  const [leaving, setLeaving] = useState<PresenceRosterRow | null>(null);
  const roster = useQuery({ queryKey: presenceKeys.roster(makerspaceId, page), queryFn: () => presenceApi.roster(makerspaceId, page), refetchInterval: 60_000 });
  const refresh = () => client.invalidateQueries({ queryKey: ["presence", "staff", makerspaceId, "roster"] });
  const checkOut = useMutation({ mutationFn: (accountId: number) => presenceApi.staffCheckOut(makerspaceId, accountId),
    onSuccess: () => { setLeaving(null); return refresh(); } });
  // Checking out the last person on a later page steps back a page: that page no longer exists (DRF 404).
  const pageGone = useStepBackPage(roster, page, setPage);
  const rows = roster.data?.results ?? [];
  // DEEP-UX-4: a name opens that member's activity (or the member drawer when the Members tab is not this role's).
  const link = useCrossLink();
  const memberLink = (accountId: number) => link("members", { member: accountId });
  return <section aria-label={t`Present now`} className="grid gap-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-muted">{roster.data ? plural(ph({ count: roster.data.count }), { one: "# person checked in now.", other: "# people checked in now." }) : t`People checked in now.`}</p>
      <button type="button" className="desk-button-brand" onClick={() => setCheckInOpen(true)}>{t`Check someone in`}</button>
    </div>
    {roster.isError && !pageGone ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger"><p>{presenceErrorText(roster.error).text}</p>
      {isRetryable(roster.error) ? <button type="button" className="desk-button min-h-11" onClick={() => { void roster.refetch(); }}>{t`Retry`}</button> : null}</div> : null}
    <DataTable<PresenceRosterRow> caption={t`People present now`} data={rows} loading={roster.isLoading} getRowId={(row) => row.account_id}
      emptyTitle={t`No one is checked in`} emptyDescription={t`Self check-ins and staff check-ins appear here.`}
      columns={[
        { key: "display_name", header: t`Person`, render: (row) => <div className="flex items-center gap-3"><IdentityChip identity={{ kind: "avatar", name: row.display_name, seed: String(row.account_id) }} />{memberLink(row.account_id) ? <RouteLink className="underline-offset-2 hover:underline" href={memberLink(row.account_id)!}>{row.display_name}</RouteLink> : <span>{row.display_name}</span>}</div> },
        { key: "status", header: t`Status`, render: (row) => presenceStatusLabels()[row.status] ?? t`Status unavailable` },
        { key: "role_label", header: t`Role` },
        { key: "started_at", header: t`Since`, render: (row) => <time className="tabular-nums" dateTime={row.started_at}>{clockTime(row.started_at)}</time> },
        { key: "expires_at", header: t`Until`, render: (row) => <time className="tabular-nums" dateTime={row.expires_at}>{clockTime(row.expires_at)}</time> },
        { key: "actions", header: <span className="sr-only">{t`Actions`}</span>, render: (row) => <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" aria-label={t`Related to ${ph({ displayName: row.display_name })}`} onClick={() => setRelated(row)}>{t`Related`}</button>
          <button type="button" className="desk-button"
            disabled={checkOut.isPending} aria-label={t`Check out ${ph({ displayName: row.display_name })}`} onClick={() => setLeaving(row)}>{t`Check out`}</button></div> },
      ]} />
    {/* UX-B P2: checking someone out ends their visit, so it is confirmed; a refusal shows inside the dialog. */}
    <ConfirmDialog open={leaving !== null} tone="danger" title={t`Check out ${ph({ leavingDisplayName: leaving?.display_name ?? "" })}?`}
      message={t`${ph({ leavingDisplayName: leaving?.display_name ?? "" })}'s visit ends now and they leave the present-now list. They can check in again later.`}
      confirmLabel={checkOut.isPending ? t`Checking out…` : t`Check out`} pending={checkOut.isPending}
      error={checkOut.error ? new Error(presenceErrorText(checkOut.error).text) : undefined}
      onCancel={() => { setLeaving(null); checkOut.reset(); }}
      onConfirm={() => { if (leaving) checkOut.mutate(leaving.account_id); }} />
    <MembershipPagination label={t`present people`} page={page} count={roster.data?.count} next={roster.data?.next} previous={roster.data?.previous} fetching={roster.isFetching} onPage={setPage} />
    {related ? <PresenceRelatedDialog makerspaceId={makerspaceId} accountId={related.account_id} name={related.display_name} onClose={() => setRelated(null)} /> : null}
    {checkInOpen ? <StaffCheckInDialog makerspaceId={makerspaceId} presets={presets} onClose={() => setCheckInOpen(false)} onDone={() => { setCheckInOpen(false); void refresh(); }} /> : null}
  </section>;
}
