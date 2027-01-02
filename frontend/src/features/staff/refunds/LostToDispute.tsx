import { ph, t } from "@lingui/core/macro";
import { formatMoney } from "../../../lib/money";

/** Money the bank took back in a lost dispute, for whoever is about to refund this charge (B25-r9 F7, O3, O4). */
export function LostToDispute({ row, currency }: {
  row: { lost_to_dispute?: string; lost_in_other_currency?: { amount: string; currency: string }[] }; currency: string;
}) {
  return <>
    {Number(row.lost_to_dispute ?? 0) > 0 ? <p className="text-sm text-ink">{t`The bank already took ${ph({ lost: formatMoney(row.lost_to_dispute ?? "0", currency) })} back in a dispute. That money cannot be refunded again.`}</p> : null}
    {(row.lost_in_other_currency ?? []).map((loss, index) => <p key={index} className="text-sm text-ink">{t`The bank also took ${ph({ lost: formatMoney(loss.amount, loss.currency) })} back in a dispute, in another currency than this charge. It is not taken off the amount here. Look at your payment provider before you refund.`}</p>)}
  </>;
}
