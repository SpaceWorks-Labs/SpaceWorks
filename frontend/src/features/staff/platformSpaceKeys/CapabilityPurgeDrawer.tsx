import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { DetailDrawer, ErrorText, ListRow, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import type { HealthCard } from "../platformSpaces/spacesApi";
import { useCapabilityPlans, usePurgeCapability, type CapabilityPlan } from "./spaceKeysApi";
import { TypedConfirmDialog } from "./TypedConfirmDialog";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { FEATURE_DEFINITIONS } from "../../../lib/features";

/** A capability key (`machines.tobuy`) by its feature switch name; an unknown key shows as sent. */
const capabilityLabel = (key: string) => FEATURE_DEFINITIONS.find(feature => feature.key === key)?.label ?? key;
const total = (plan: CapabilityPlan) => Object.values(plan.counts).reduce((sum, count) => sum + count, 0);
// What a purge preview counts (backend makerspaces/capability_purge_plans*.py), as people read it.
const COUNT_NAMES = (): Record<string, string> => ({
  actions: t`Actions`, amendments: t`Amendments`, calendar_feeds: t`Calendar feeds`, card_designs: t`Card designs`,
  dispatches: t`Dispatches`, documents: t`Documents`, downtime_periods: t`Downtime periods`, event_id_cards: t`Event ID cards`,
  guest_certifications: t`Guest certifications`, id_programmes: t`ID programmes`, incidents: t`Incidents`,
  induction_links: t`Induction links`, inventory: t`Inventory`, issues: t`Issues`, logs: t`Logs`,
  organization_hours_banks: t`Organization hour banks`, organization_hours_ledger_rows: t`Organization hour entries`,
  organization_links: t`Organization links`, photos: t`Photos`, programme_cards: t`Programme cards`, receipts: t`Receipts`,
  rooms: t`Rooms`, schedules: t`Schedules`, sessions: t`Sessions`, supervised_sessions: t`Supervised sessions`,
  supervisees: t`Supervisees`, to_buy_items: t`To-buy items`, uses: t`Uses`, warranties: t`Warranties`, work_orders: t`Work orders`,
});
const counts = (plan: CapabilityPlan) => {
  const names = COUNT_NAMES();
  return Object.entries(plan.counts).map(([name, count]) => t`${ph({ name: names[name] ?? name.replace(/_/g, " ") })}: ${count}`).join(" · ");
};

/** Delete a switched-off capability's data for good: a preview of every row first, the key typed back, then a fresh sign-in. */
export function CapabilityPurgeDrawer({ card, onClose }: { card: Pick<HealthCard, "id" | "name">; onClose: () => void }) {
  const plans = useCapabilityPlans(card.id);
  const purge = usePurgeCapability(card.id);
  const [chosen, setChosen] = useState<CapabilityPlan | null>(null);
  return <DetailDrawer open title={t`Feature data of ${ph({ cardName: card.name })}`} onClose={onClose}>
    <div className="grid gap-4">
      <p className="text-sm text-muted">{t`Switching a feature off keeps its data, and switching it back on restores everything. Purging deletes that data for good. It is recorded in this space's audit log, which its managers can read.`}</p>
      {plans.isLoading ? <LogoLoader size={48} className="min-h-40 py-3" /> : plans.isError || !plans.data
        ? <ErrorText resource={t`capability data`} onRetry={isRetryable(plans.error) ? () => { void plans.refetch(); } : undefined} />
        : <div className="grid gap-2">{plans.data.map(plan => <ListRow key={plan.key} title={capabilityLabel(plan.key)}
          meta={<>{plan.summary}<br />{counts(plan) || t`Nothing stored.`}</>}
          right={plan.switched_on ? <StatusPill label={t`Switched on`} tone="neutral" />
            : <button type="button" className="desk-button-danger-outline" disabled={!total(plan)}
              aria-label={t`Purge ${ph({ capabilityLabel: capabilityLabel(plan.key) })} data`} onClick={() => { purge.reset(); setChosen(plan); }}>{t`Purge…`}</button>} />)}
        </div>}
    </div>
    {chosen ? <TypedConfirmDialog title={t`Purge ${ph({ capabilityLabel: capabilityLabel(chosen.key) })} data`} confirmLabel={t`Purge for good`} expected={chosen.key}
      hint={t`The capability key, exactly.`} pending={purge.isPending} error={purge.error} onCancel={() => setChosen(null)}
      message={<>{t`This deletes, at ${ph({ cardName: card.name })}: ${ph({ counts: counts(chosen) })}. It cannot be undone.`}</>}
      onConfirm={typed => purge.mutate({ key: chosen.key, confirm: typed },
        { onSuccess: () => { toast(t`${ph({ capabilityLabel: capabilityLabel(chosen.key) })} data purged.`); setChosen(null); } })} /> : null}
  </DetailDrawer>;
}
