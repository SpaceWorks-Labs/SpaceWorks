import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";

import { ErrorBlock } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { formatMoney } from "../../../lib/money";

// `refund_policy_membership` / `refund_policy` bands, in words (never the raw code).
const bandWords = (band: string) => band === "full" ? t`full refund window` : band === "partial" ? t`partial refund window`
  : band === "pro_rata" ? t`unused part of the term` : band === "never_started" ? t`term not started`
    : band === "none" ? t`no refund window` : band.replace(/_/g, " ");

type Suggestion = { applies: boolean; suggested_amount: string | null; currency: string; band: string };

/** X20 + X21 on a membership refund case: the policy's suggestion if cancelled today, and the
 * "keep membership" tick (unticked, approving ends the term the payment bought). */
export function MembershipRefundExtras({ makerspaceId, caseId, keepMembership, onKeepMembership }: {
  makerspaceId: number; caseId: number; keepMembership: boolean; onKeepMembership: (keep: boolean) => void;
}) {
  const suggestion = useQuery({ queryKey: ["refund-cases", makerspaceId, "membership-suggestion", caseId],
    queryFn: () => staffRequest<Suggestion>(`/admin/makerspaces/${makerspaceId}/refund-cases/${caseId}/membership-suggestion`), retry: false });
  const data = suggestion.data;
  return <div className="grid gap-2">
    {suggestion.isError ? <ErrorBlock error={suggestion.error} resource={t`the refund suggestion`} onRetry={isRetryable(suggestion.error) ? () => void suggestion.refetch() : undefined} /> : null}
    {data?.applies && data.suggested_amount != null ? <p className="text-sm text-ink">{data.band
      ? t`If cancelled today the membership policy suggests ${ph({ suggestedAmount: formatMoney(data.suggested_amount, data.currency) })} (${ph({ bandWords: bandWords(data.band) })}).`
      : t`If cancelled today the membership policy suggests ${ph({ suggestedAmount: formatMoney(data.suggested_amount, data.currency) })}.`}</p> : null}
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input className="h-4 w-4" type="checkbox" checked={keepMembership} onChange={(event) => onKeepMembership(event.target.checked)} />
      {t`Keep the membership (do not end the term this payment bought)`}</label>
    {!keepMembership ? <p className="text-sm text-muted">{t`Approving ends that term now, so its card stops verifying. An early-paid term that has not started is cancelled.`}</p> : null}
  </div>;
}
