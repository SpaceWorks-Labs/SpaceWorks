import { ph, t } from "@lingui/core/macro";
import { useEffect, useState, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { formatMoney, formatPrice } from "../../../lib/money";
import { PayNextStep } from "../../payments/PayNextStep";
import { guestErrorText, guestKeys, guestMemberApi, operationId, type PurchaseResult } from "../api";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { entitlementSummary } from "../labels";

/**
 * Buy a day pass from the member area (decision 223 b). A priced pass is pending until paid,
 * online when the space offers it or at the desk; PayNextStep says where. Hidden when the
 * space sells none, or the feature is off (the list answers 404).
 */
export function DayPassShop({ makerspaceId, paymentsHref }: { makerspaceId: number; paymentsHref: string }) {
  const client = useQueryClient();
  const [day, setDay] = useState("");
  const [bought, setBought] = useState<PurchaseResult | null>(null);
  const offers = useQuery({ queryKey: guestKeys.offers(makerspaceId), queryFn: () => guestMemberApi.offers(makerspaceId), retry: false });
  // UIUX-AUDIT-1.0.0 (UX-A): one operation key per attempted purchase (product + day), kept across a retry after a
  // timeout, so the server can answer the first purchase again instead of charging twice. A success starts a new one.
  const keys = useRef(new Map<string, string>());
  const keyFor = (productId: number, purchaseDay: string) => {
    const slot = `${productId}:${purchaseDay}`;
    if (!keys.current.has(slot)) keys.current.set(slot, operationId());
    return keys.current.get(slot)!;
  };
  const buy = useMutation({
    mutationFn: ({ productId, purchaseDay }: { productId: number; purchaseDay: string }) => guestMemberApi.purchase(makerspaceId, productId,
      { ...(purchaseDay ? { day: purchaseDay } : {}), operation_id: keyFor(productId, purchaseDay) }),
    onSuccess: (result) => {
      keys.current.clear();
      setBought(result);
      void client.invalidateQueries({ queryKey: guestKeys.mine(makerspaceId) });
      void client.invalidateQueries({ queryKey: ["member"] });
    },
  });
  const rows = offers.data ?? [];
  const attempted = buy.variables;
  // persona-fx-public F9: "Get a day pass" on the public page links to `member#day-passes`; land on this section once it exists.
  const headingRef = useRef<HTMLHeadingElement>(null);
  const hasRows = rows.length > 0;
  useEffect(() => {
    if (!hasRows || window.location.hash !== "#day-passes") return;
    headingRef.current?.scrollIntoView?.({ block: "start" });
    headingRef.current?.focus();
  }, [hasRows]);
  const errors = placeFieldErrors(buy.error, ["day"], buy.error ? guestErrorText(buy.error) : "");
  if (offers.error && isRetryable(offers.error)) return <QueryErrors queries={[offers]} />;
  if (offers.isError || (offers.isSuccess && !rows.length)) return null;
  return <section id="day-passes" aria-labelledby="day-pass-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="day-pass-title" ref={headingRef} tabIndex={-1} className="title-panel">{t`Day passes`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Visit for a day without joining. A day pass is not a membership.`}</p></div>
    {offers.isLoading ? <LogoLoader label={t`Loading day passes…`} size={48} className="min-h-16 py-3" /> : null}
    <Field label={t`Day`} error={errors.on("day")} hint={t`Leave blank for today.`} className="max-w-xs">
      <input className="desk-input" type="date" value={day} disabled={buy.isPending} onChange={(event) => { buy.reset(); setDay(event.target.value); }} />
    </Field>
    <ul className="grid gap-2">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-control border border-line p-3">
        <span className="min-w-0 flex-1 basis-40 text-sm font-semibold text-ink">{row.name}<span className="font-normal text-muted"> · {formatPrice(row.amount, row.currency)}</span>
          {row.entitlements ? <span className="block font-normal text-muted">{entitlementSummary(row.entitlements)}</span> : null}</span>
        <button type="button" className="desk-button-brand min-h-11" disabled={buy.isPending}
          onClick={() => { setBought(null); buy.mutate({ productId: row.id, purchaseDay: day }); }}>{buy.isPending && attempted?.productId === row.id ? t`Buying…` : t`Buy ${ph({ name: row.name })}`}</button>
      </li>)}
    </ul>
    {bought ? <LiveStatus as="div" className="text-sm">
      <p className="font-semibold text-ink">{bought.payment_id && Number(bought.amount) > 0
        ? t`Your pass is reserved. ${ph({ boughtAmount: formatMoney(bought.amount, bought.currency) })} is due before it goes live.`
        : t`Your day pass is ready. It appears under My passes.`}</p>
      {bought.payment_id && bought.payment_status === "pending" ? <PayNextStep paymentsHref={paymentsHref} /> : null}
    </LiveStatus> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={buy.error && isRetryable(buy.error) && attempted ? () => buy.mutate(attempted) : undefined} /> : null}
  </section>;
}
