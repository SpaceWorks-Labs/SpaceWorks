import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { ConfirmDialog, EmptyState, ErrorBlock, ErrorText } from "../../../components/ui";
import { RouteLink } from "../../../components/ui/RouteLink";
import { useCrossLink } from "../crossLinks/staffHref";
import { eligibilityApi, eligibilityKeys, useEligibility, type EligibilityArea, type EligibilityChoices, type EligibilityRule } from "./eligibilityApi";
import { AUDIENCE_LABELS, RuleEditor, isIncomplete, ruleFieldNames } from "./RuleEditor";

const AREA_LABELS: Record<string, () => string> = {
  booking: () => t`Bookings`, event: () => t`Events and classes`, loan: () => t`Tool loans`, machine: () => t`Machine use`,
  shop: () => t`Shop`, guest_pass: () => t`Day and guest passes`, public_inventory: () => t`Public inventory`,
  volunteering: () => t`Volunteering`,
};

/** One area: the audience, the optional extra conditions, Save / Reset to the built-in behaviour. */
function AreaCard({ makerspaceId, area, choices }: { makerspaceId: number; area: EligibilityArea; choices?: EligibilityChoices }) {
  const client = useQueryClient();
  const [rule, setRule] = useState<EligibilityRule | null>(area.default);
  const [removeTarget, setRemoveTarget] = useState<string | null>(null);
  const removing = useRef(false);
  const refresh = () => void client.invalidateQueries({ queryKey: eligibilityKeys.all(makerspaceId) });
  const save = useMutation({ mutationFn: (next: EligibilityRule | null) => eligibilityApi.set(makerspaceId, area.area, next), onSuccess: refresh });
  const clearOverride = useMutation({
    mutationFn: (key: string) => eligibilityApi.set(makerspaceId, area.area, null, key),
    onSuccess: refresh,
    onSettled: () => { removing.current = false; setRemoveTarget(null); },
  });
  const remove = (key: string) => {
    if (removing.current || clearOverride.isPending) return;
    removing.current = true;
    clearOverride.mutate(key);
  };
  const nameOf = (key: string) => area.overrides.find(item => item.item_key === key)?.item_name || key;
  const itemKey = nameOf(removeTarget ?? "");
  const label = AREA_LABELS[area.area]?.() ?? area.area;
  const builtIn = AUDIENCE_LABELS[area.legacy_audience]?.() ?? area.legacy_audience;
  // UX-B: a Save 400 sits on the rule field it names; anything else (and a failed override removal) stays in the alert.
  const placed = placeFieldErrors(save.error, ruleFieldNames(rule));
  const canSave = !save.isPending && !isIncomplete(rule);
  const submit = () => { if (canSave) save.mutate(rule); };
  return <section aria-label={label} className="grid gap-3 rounded-lg border border-line p-4">
    <h3 className="title-section">{label}</h3>
    <RuleEditor rule={rule} onChange={setRule} choices={choices} builtIn={builtIn} errorOn={placed.on} />
    {area.overrides.length ? <ul className="grid gap-1 text-sm">{area.overrides.map(item => <li key={item.item_key} className="flex items-center justify-between gap-3">
      <span>{nameOf(item.item_key)}: {AUDIENCE_LABELS[item.rule.audience]?.() ?? item.rule.audience}</span>
      <button type="button" className="desk-button" disabled={clearOverride.isPending} aria-label={t`Remove the override for ${ph({ itemKey: nameOf(item.item_key) })}`}
        onClick={() => setRemoveTarget(item.item_key)}>{t`Remove override`}</button></li>)}</ul> : null}
    <div><button type="button" className="desk-button-primary min-h-11" disabled={!canSave}
      onClick={submit}>{rule ? t`Save` : t`Use the built-in behaviour`}</button></div>
    {placed.general ? <ErrorText message={placed.general} onRetry={canSave && isRetryable(save.error) ? submit : undefined} /> : null}
    <ErrorBlock error={clearOverride.error} onRetry={() => { if (clearOverride.variables) remove(clearOverride.variables); }} />
    <ConfirmDialog open={removeTarget !== null} tone="danger" pending={clearOverride.isPending}
      title={t`Remove eligibility override?`} confirmLabel={t`Remove override`}
      message={t`This removes any eligibility override for ${itemKey}. The item will use the space default. This cannot be undone.`}
      onCancel={() => setRemoveTarget(null)} onConfirm={() => { if (removeTarget !== null) remove(removeTarget); }} />
  </section>;
}

/** Settings > Who can use (decision 977): one default per area; an item (room, event, machine...) can override it. */
export function EligibilitySettings({ makerspaceId }: { makerspaceId: number }) {
  const query = useEligibility(makerspaceId);
  const plansHref = useCrossLink()("members", { section: "plans" });
  if (query.isLoading) return <LogoLoader />;
  if (query.error || !query.data) return <ErrorBlock error={query.error ?? new Error(t`Could not load these settings.`)} onRetry={() => { void query.refetch(); }} />;
  if (!query.data.areas.length) return <EmptyState title={t`Nothing to set yet.`} />;
  return <div className="grid gap-4">
    <p className="text-sm text-muted">{t`Choose who may use each part of your space. Where you set nothing, each part keeps the way it works today.`}
      {plansHref ? <> <RouteLink href={plansHref} className="font-semibold text-accent-ink underline-offset-2 hover:underline">{t`Membership plans`}</RouteLink>{t` can be picked as an audience.`}</> : null}</p>
    {query.data.areas.map(area => <AreaCard key={`${makerspaceId}-${area.area}-${JSON.stringify(area.default)}`}
      makerspaceId={makerspaceId} area={area} choices={query.data.choices} />)}
  </div>;
}
