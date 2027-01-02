import { ph, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { ActionControl, Field, StatusPill } from "../../components/ui";
import { formatDateTime, formatNumber } from "../../lib/format";
import { formatMoney } from "../../lib/money";
import { planErrorText, resolveRenewalCreditReview, type RenewalCreditDecision, type RenewalCreditReview } from "./membershipPlansApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function RenewalCreditReviewForm({ termId, review, onResolved }: {
  termId: number;
  review: RenewalCreditReview;
  onResolved: () => void;
}) {
  const [selected, setSelected] = useState<number[]>([]);
  const [verifiedCurrency, setVerifiedCurrency] = useState("");
  const resolution = useMutation({
    mutationFn: (decision: RenewalCreditDecision) => resolveRenewalCreditReview(termId, decision),
    onSuccess: onResolved,
  });
  const chosen = review.candidates.filter((credit) => selected.includes(credit.id));
  const currencies = [...new Set(chosen.map((credit) => credit.currency).filter(Boolean))];
  const needsCurrency = chosen.length > 0 && chosen.some((credit) => !credit.currency);
  const currency = needsCurrency ? verifiedCurrency.trim().toLowerCase() : currencies[0] ?? "";
  const multipleBatches = new Set(chosen.map((credit) => credit.applied_at)).size > 1;
  const canRestore = chosen.length > 0 && !multipleBatches && /^[a-z]{3}$/.test(currency)
    && currencies.every((known) => known === currency);

  return <div className="grid w-full gap-2 rounded-xl border border-line bg-surface p-3">
    <div><StatusPill tone="warn" label={t`Renewal cancellation needs credit review`} /></div>
    <fieldset className="grid gap-1">
      <legend className="text-sm font-semibold text-ink">{t`Candidate credits`}</legend>
      {review.candidates.length === 0 ? <p className="text-sm text-muted">{t`No candidate credits were found.`}</p> : null}
      {review.candidates.map((credit) => {
        const amount = credit.currency ? formatMoney(credit.amount, credit.currency)
          : t`${ph({ creditAmount: formatNumber(Number(credit.amount), { maximumFractionDigits: 3 }) })} (currency unrecorded)`;
        const appliedAt = formatDateTime(credit.applied_at, { dateStyle: "medium", timeStyle: "medium" });
        const label = t`Credit ${ph({ creditId: formatNumber(credit.id) })} · ${amount} · applied ${appliedAt}`;
        return review.can_resolve ? <label className="flex min-h-11 items-center gap-2 text-sm" key={credit.id}>
          <input type="checkbox" checked={selected.includes(credit.id)} disabled={resolution.isPending}
            onChange={(event) => setSelected(event.target.checked ? [...selected, credit.id] : selected.filter((id) => id !== credit.id))} />
          {label}
        </label> : <p key={credit.id} className="text-sm">{label}</p>;
      })}
    </fieldset>
    {review.can_resolve ? <>
      {multipleBatches ? <LiveStatus className="text-sm text-ink">{t`Select credits from one application batch.`}</LiveStatus> : null}
      {needsCurrency ? <Field label={t`Verified renewal currency`}>
        <input className="desk-input" maxLength={3} value={verifiedCurrency} disabled={resolution.isPending}
          onChange={(event) => setVerifiedCurrency(event.target.value)} />
      </Field> : null}
      <div className="flex flex-wrap gap-2">
        <ActionControl primary action={{ label: t`Restore verified credits`, disabled: !canRestore, pending: resolution.isPending,
          disabledReason: !chosen.length ? t`Select the credits to restore first.` : multipleBatches ? t`Select credits from one application batch.` : t`Enter the three-letter currency these credits were recorded in.`,
          confirm: { title: t`Restore the selected credits?`, message: t`Confirm these are the credits applied to this renewal. Their recorded values will be returned to the member.`, confirmLabel: t`Restore credits` },
          onClick: () => resolution.mutate({ credit_ids: chosen.map((credit) => credit.id), currency }) }} />
        <ActionControl action={{ label: t`Confirm no credit is due`, disabled: chosen.length > 0 || resolution.isPending,
          disabledReason: resolution.isPending ? t`Wait for the current decision.` : t`Clear the selected credits first.`,
          confirm: { title: t`Complete cancellation without a credit?`, message: t`Confirm that the records show no credit is due for this renewal.` },
          onClick: () => resolution.mutate({ credit_ids: [] }) }} />
      </div>
    </> : <p className="text-sm text-muted">{t`A makerspace manager with payment-recording access must resolve this review.`}</p>}
    {resolution.error ? <p role="alert" className="text-sm text-danger">{planErrorText(resolution.error, t`Could not resolve the credit review.`)}</p> : null}
  </div>;
}
