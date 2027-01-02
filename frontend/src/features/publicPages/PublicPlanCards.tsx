import { formatDate } from "../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import type * as Api from "../../generated/api";
import { RouteLink } from "../../components/ui/RouteLink";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { useChargesOn } from "../../lib/charges";
import { formatMoney, formatPrice } from "../../lib/money";

const PERIOD = (): Record<string, string> => ({ monthly: t`per month`, yearly: t`per year` });

/** The billing period of a priced plan, in words. */
export function cadence(plan: Pick<Api.PublicPlanCard, "plan_type" | "interval" | "custom_days" | "fixed_end_date">) {
  if (plan.plan_type === "lifetime") return t`once, for life`;
  if (plan.plan_type === "financial_year") return t`for the financial year`;
  // A date-only end is a calendar day: formatDate reads and prints it in UTC, so no viewer sees the day before.
  if (plan.plan_type === "fixed_end" && plan.fixed_end_date) return t`until ${ph({ endDate: formatDate(plan.fixed_end_date) })}`;
  if (plan.interval === "custom_days") {
    return plan.custom_days ? plural(ph({ days: plan.custom_days }), { one: "every day", other: "every # days" }) : "";
  }
  return PERIOD()[plan.interval] ?? "";
}

/** X5: the space's listed membership plans with prices and a way to join. No price shows while membership charges are off (#184). */
export function PublicPlanCards({ rows, slug }: { rows: Api.PublicPlanCard[]; slug?: string }) {
  const showPrice = useChargesOn("membership", slug);
  const mode = useOptionalTenant()?.mode ?? "central";
  return <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{rows.map((plan) => <li key={plan.id}
    className="grid content-start gap-2 rounded-xl border border-line bg-panel p-4">
    <h3 className="title-section">{plan.name}</h3>
    {showPrice ? <p className="text-2xl font-semibold tabular-nums">{formatPrice(plan.amount, plan.currency)}
      {Number(plan.amount) > 0 ? <span className="ml-1 text-sm font-normal text-muted">{cadence(plan)}</span> : null}</p> : null}
    {plan.description ? <p className="whitespace-pre-wrap text-sm text-muted">{plan.description}</p> : null}
    {showPrice && Number(plan.joining_fee) > 0 ? <p className="text-sm text-muted">{t`Joining fee ${ph({ joiningFee: formatMoney(plan.joining_fee, plan.currency) })}`}</p> : null}
    {slug && plan.join_mode !== "closed" ? <RouteLink className="desk-button justify-self-start" href={tenantPath(mode, slug, "member")}>
      {plan.join_mode === "open" ? t`Join` : t`Apply`}</RouteLink> : null}
  </li>)}</ul>;
}
