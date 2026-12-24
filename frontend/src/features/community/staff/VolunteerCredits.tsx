import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, StatusPill } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText } from "../../guestPasses/api";
import { MembershipPagination } from "../../staff/MembershipPagination";
import { communityKeys, communityStaffApi } from "../api";
import { creditLabel, creditStatusLabel, hoursLabel } from "../labels";
import { LogoLoader } from "../../../components/LogoLoader";

/** Credits earned from approved hours. Only an unused credit can be voided; an applied one is history. */
export function VolunteerCredits({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const credits = useQuery({ queryKey: communityKeys.credits(makerspaceId, page), queryFn: () => communityStaffApi.credits(makerspaceId, page) });
  const leaving = useStepBackPage(credits, page, setPage);
  const voidCredit = useMutation({ mutationFn: (id: number) => communityStaffApi.voidCredit(makerspaceId, id),
    onSuccess: () => { setConfirming(null); return client.invalidateQueries({ queryKey: communityKeys.all(makerspaceId) }); } });
  const rows = credits.isError ? [] : credits.data?.results ?? [];
  return <section aria-labelledby="volunteer-credits-title" className="grid gap-3">
    <h3 id="volunteer-credits-title" className="title-section">{t`Volunteer credits`}</h3>
    {credits.isLoading ? <LogoLoader label={t`Loading credits…`} size={48} className="min-h-16 py-3" /> : null}
    {credits.isError && !leaving ? <ErrorText message={guestErrorText(credits.error)}
      onRetry={isRetryable(credits.error) ? () => void credits.refetch() : undefined} /> : null}
    {credits.isSuccess && !rows.length ? <EmptyState message={t`No credits earned yet.`} /> : null}
    <ul className="grid gap-2">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-control border border-line p-3 text-sm">
        <span className="min-w-0 flex-1 basis-48 text-ink">{row.member_name || t`Member #${ph({ member: row.member })}`} · {creditLabel(row)}
          <span className="text-muted"> · {t`from ${ph({ hoursLabel: hoursLabel(row.minutes_converted) })}`} · {formatDate(row.created_at)}</span></span>
        <StatusPill tone={row.status === "available" ? "success" : "neutral"} label={creditStatusLabel(row.status)} />
        {row.status === "available" ? <button type="button" className="desk-button-ghost min-h-11" disabled={voidCredit.isPending} onClick={() => { voidCredit.reset(); setConfirming(row.id); }}>{t`Void`}</button> : null}
      </li>)}
    </ul>
    {confirming !== null && credits.isSuccess ? <ConfirmDialog open tone="danger" title={t`Void`} confirmLabel={voidCredit.error && isRetryable(voidCredit.error) ? t`Retry` : t`Void`}
      message={t`The credit will stay in history and can no longer be applied to a charge.`} pending={voidCredit.isPending} error={voidCredit.error}
      onCancel={() => setConfirming(null)} onConfirm={() => voidCredit.mutate(confirming)} /> : null}
    <MembershipPagination label="credits" page={page} count={credits.data?.count} next={credits.data?.next} previous={credits.data?.previous} fetching={credits.isFetching} onPage={setPage} />
  </section>;
}
