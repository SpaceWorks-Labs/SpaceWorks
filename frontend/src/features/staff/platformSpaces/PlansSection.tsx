import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { EmptyState, ErrorText, ListRow, StatusPill } from "../../../components/ui";
import { PlanForm } from "./PlanForm";
import { formatMoney, usePlans, type HostingPlan } from "./plansApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

function summary(plan: HostingPlan) {
  const amount = formatMoney(plan.price_minor, plan.currency);
  const price = plan.billing_period === "none" ? t`No recurring bill` : plan.billing_period === "yearly" ? t`${amount} a year` : t`${amount} a month`;
  const spaces = plural(ph({ spaceCount: plan.space_count }), { one: "# space", other: "# spaces" });
  return plan.trial_days ? t`${price} · ${ph({ trialDays: plan.trial_days })}-day trial · ${spaces}` : t`${price} · ${spaces}`;
}

/** Hosting plans: the limits and price a hosted space runs under. Assign one from a space's Manage menu. */
export function PlansSection() {
  const plans = usePlans();
  const [editing, setEditing] = useState<HostingPlan | "new" | null>(null);
  if (editing) return <PlanForm plan={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />;
  return <div className="grid gap-4">
    <button type="button" className="desk-button-primary w-full sm:w-fit" onClick={() => setEditing("new")}>{t`New plan`}</button>
    {plans.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : plans.isError ? <ErrorText resource={t`hosting plans`} onRetry={isRetryable(plans.error) ? () => { void plans.refetch(); } : undefined} />
      : !plans.data?.length ? <EmptyState message={t`No plans yet. A plan bundles a price with limits such as members, storage and emails. Without a plan or a limit set by you, a space is unlimited.`} />
      : <div className="grid gap-3">{plans.data.map(plan => <ListRow key={plan.id} title={plan.name} meta={summary(plan)}
        right={<div className="flex flex-wrap items-center gap-2">
          {!plan.is_active ? <StatusPill label={t`Retired`} /> : null}
          <button type="button" className="desk-button" aria-label={t`Edit ${ph({ name: plan.name })}`} onClick={() => setEditing(plan)}>{t`Edit`}</button>
        </div>} />)}</div>}
  </div>;
}
