import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useState } from "react";

import { ConfirmDialog, ErrorText } from "../../../components/ui";
import type { OpenItem } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { formatMoney } from "../paymentsApi";

const path = (makerspaceId: number) => `/admin/makerspace/${makerspaceId}/price-drop-open-items`;

/**
 * Money a price drop owes that no refund case could carry (the payment has less left than that).
 * It stays here until staff say it was dealt with, or a refund made by hand covers it.
 */
export function PriceDropOpenItems({ makerspaceId, canSettle }: { makerspaceId: number; canSettle: boolean }) {
  const client = useQueryClient();
  const queryKey = ["price-drop-open-items", makerspaceId];
  const [asked, setAsked] = useState<OpenItem | null>(null);
  // Finance only: anyone else gets 403 and sees nothing here.
  const items = useQuery({ queryKey, queryFn: () => staffRequest<OpenItem[]>(path(makerspaceId)), retry: false });
  const settle = useMutation({
    mutationFn: (item: OpenItem) => staffRequest<void>(`${path(makerspaceId)}/settle`, {
      method: "POST", body: JSON.stringify({ registration_id: item.registration_id, payment_id: item.payment_id,
        amount: item.amount }) }),
    // Also after a refusal: a changed amount must be read again before settling.
    onSettled: () => { setAsked(null); void client.invalidateQueries({ queryKey }); },
  });
  const rows = Array.isArray(items.data) ? items.data : [];
  // Owed money must not disappear because one read failed.
  if (!items.data && items.error && isRetryable(items.error))
    return <ErrorText resource={t`the money still owed after price drops`} onRetry={() => void items.refetch()} />;
  if (!rows.length) return null;
  const heading = t({ id: "finance.priceDrop.openItems", message: "Still owed after a price drop" });
  return <section aria-label={heading} className="mb-4 grid gap-2 text-sm">
    <h2 className="font-semibold text-ink">{heading}</h2>
    <p className="text-muted">{t({ id: "finance.priceDrop.openItemsHelp",
      message: "No refund case could carry these. Pay the person back, then mark the line settled." })}</p>
    <ul className="grid gap-1">{rows.map(item => {
      const amount = formatMoney(item.amount, item.currency);
      const since = formatDate(item.since);
      return <li key={`${item.registration_id}-${item.payment_id}`}
        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-3 py-2">
        <span className="min-w-0 break-words text-ink">{t({ id: "finance.priceDrop.openItem",
          message: `Registration #${ph({ registration: item.registration_id })} · ${ph({ label: item.label })} · since ${since}` })}
          {item.given_back ? <span className="block font-semibold">{t({ id: "finance.priceDrop.givenBack",
            message: `This payment already gave back ${ph({ givenBack: formatMoney(item.given_back, item.currency) })} of ${ph({ charged: formatMoney(item.charged, item.currency) })}. Check whether that covered this person before paying more.` })}</span> : null}</span>
        <span className="flex items-center gap-3"><span className="font-semibold tabular-nums text-ink">{amount}</span>
          {canSettle ? <button type="button" className="desk-button min-h-11" disabled={settle.isPending}
            onClick={() => setAsked(item)}>
            {t({ id: "finance.priceDrop.markSettled", message: "Mark settled" })}</button> : null}</span>
      </li>;
    })}</ul>
    {settle.error ? <p role="alert" className="text-danger">{settle.error.message}</p> : null}
    <ConfirmDialog open={asked !== null} pending={settle.isPending}
      title={t({ id: "finance.priceDrop.settleTitle", message: "Mark as settled?" })}
      message={asked ? t({ id: "finance.priceDrop.settleConfirm",
        message: `Mark ${ph({ amount: formatMoney(asked.amount, asked.currency) })} as settled? Do this only after the person has the money back.` }) : ""}
      confirmLabel={t({ id: "finance.priceDrop.markSettled", message: "Mark settled" })}
      onConfirm={() => { if (asked) settle.mutate(asked); }} onCancel={() => setAsked(null)} />
  </section>;
}
