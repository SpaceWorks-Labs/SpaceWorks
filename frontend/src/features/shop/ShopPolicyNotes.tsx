import { ph, plural, t } from "@lingui/core/macro";
import { formatNumber } from "../../lib/format";
import type { ShopSummary } from "./shopApi";

/** Whole hours only when exact (150 minutes never rounds to "3 hours"); the unit words come from Intl. */
function holdDuration(minutes: number): string {
  const unit = (value: number, name: "hour" | "minute") => formatNumber(value, { style: "unit", unit: name, unitDisplay: "long" });
  return minutes >= 120 && minutes % 60 === 0 ? unit(minutes / 60, "hour") : unit(minutes, "minute");
}

/** What a buyer agrees to, shown before any payment step: pickup, holds, returns and the space's own policy. */
export function ShopPolicyNotes({ shop }: { shop: ShopSummary }) {
  const hold = shop.hold_minutes ? holdDuration(shop.hold_minutes) : "";
  return <section aria-label={t`Before you order`} className="grid gap-2 rounded-xl border border-line p-4 text-sm leading-6">
    <h3 className="title-section">{t`Before you order`}</h3>
    <p>{shop.pickup_events.length ? t`Orders are collected in person, at the space or at one of its events.` : t`Orders are collected in person at the space.`}
      {" "}{shop.pay_online ? t`You can pay online now or at the desk.` : t`You pay at the desk when you collect.`}</p>
    {shop.pickup_note ? <p className="whitespace-pre-wrap">{shop.pickup_note}</p> : null}
    {hold ? <p>{t`We keep your items aside for ${ph({ hold })} while you pay.`}</p> : null}
    {shop.returns_days > 0 ? <p>{plural(ph({ returnsDays: shop.returns_days }), { one: "Returns are accepted at the desk within # day of payment.", other: "Returns are accepted at the desk within # days of payment." })}</p> : null}
    {shop.policy_text ? <p className="whitespace-pre-wrap text-muted">{shop.policy_text}</p> : null}
  </section>;
}
