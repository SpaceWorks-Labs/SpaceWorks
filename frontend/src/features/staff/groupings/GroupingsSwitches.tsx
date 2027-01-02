import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, SettingsRow } from "../../../components/ui";
import { changeFeatures } from "../modules/useModuleSwitches";
import { GROUPING_SCOPED_STAFF_SWITCH, GROUPINGS_SWITCH, agreeTo, freshLimitedStaff, liftsStaffLimits, limitReleaseText, useLimitedStaff } from "../units/limitRelease";

type Space = { id: number; enabled_features?: string[] };

/** The two decision-960 switches, both off by default. Scoped staff needs groupings; turning groupings off turns it off too. */
export function GroupingsSwitches({ space }: { space: Space }) {
  const client = useQueryClient();
  const features = space.enabled_features ?? [];
  const on = features.includes(GROUPINGS_SWITCH);
  const scopedOn = features.includes(GROUPING_SCOPED_STAFF_SWITCH);
  const limitedStaff = useLimitedStaff(space.id, scopedOn);
  // UX-B: switching either off widens what grouping-limited staff see, so it is confirmed with that consequence.
  const [confirmOff, setConfirmOff] = useState<string | null>(null);
  const ask = useMutation({ mutationFn: async (key: string) => { if (scopedOn) await freshLimitedStaff(client, space.id); return key; }, onSuccess: setConfirmOff });
  const update = useMutation({
    mutationFn: (delta: Parameters<typeof changeFeatures>[1]) => changeFeatures(space.id, delta),
    onSuccess: () => {
      setConfirmOff(null);
      void client.invalidateQueries({ queryKey: ["makerspace-settings", space.id] });
      void client.invalidateQueries({ queryKey: ["makerspaces"] });
      void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
      void client.invalidateQueries({ queryKey: ["groupings", space.id] });
      void client.invalidateQueries({ queryKey: ["modules", space.id] });
    },
    // Someone else gains access than the question said: it is asked again with the names of now.
    onError: error => { if (liftsStaffLimits(error)) void client.invalidateQueries({ queryKey: ["modules", space.id] }); },
  });
  const apply = (key: string, checked: boolean) => {
    const remove = key === GROUPINGS_SWITCH ? [key, GROUPING_SCOPED_STAFF_SWITCH] : [key];
    update.mutate(checked ? { add: [key] } : { remove, confirmStaffLimits: agreeTo(["groupings"], limitedStaff) });
  };
  const effect = scopedOn ? limitReleaseText(["groupings"], limitedStaff) : "";
  const kept = confirmOff === GROUPINGS_SWITCH
    ? t`Grouping values, smart groups and every staff grouping limit stop applying. The dimensions and values are kept for when you switch it back on.`
    : t`The limits you saved are kept for when you switch this back on.`;
  const box = (key: string, checked: boolean, label: string) => <label className="flex min-h-11 items-start gap-3 text-sm text-ink">
    <input type="checkbox" className="mt-0.5 h-5 w-5 accent-accent" checked={checked} disabled={update.isPending || ask.isPending}
      onChange={event => { if (event.target.checked) apply(key, true); else { update.reset(); ask.mutate(key); } }} /><span className="font-semibold">{label}</span></label>;
  return <>
    <SettingsRow label={t`Member groupings`} helper={t`Slice members by dimensions you define, such as region or skill level. Members pick a value when they join, staff can change it, and saved smart groups filter the member list.`}>
      {box(GROUPINGS_SWITCH, on, t`Use member groupings`)}
    </SettingsRow>
    {on ? <SettingsRow label={t`Grouping-scoped staff`} helper={t`Limit a staff member to the members holding chosen grouping values, on top of any unit limit.`}>
      {box(GROUPING_SCOPED_STAFF_SWITCH, scopedOn, t`Allow grouping limits on staff`)}
    </SettingsRow> : null}
    {(update.error || ask.error) && !confirmOff ? <ErrorText message={(update.error || ask.error)!.message} /> : null}
    <ConfirmDialog open={confirmOff !== null} tone="danger" confirmLabel={t`Switch off`} pending={update.isPending} error={update.error}
      title={confirmOff === GROUPINGS_SWITCH ? t`Switch off member groupings?` : t`Switch off grouping limits on staff?`}
      message={effect ? `${effect} ${kept}` : kept}
      onCancel={() => { setConfirmOff(null); update.reset(); }} onConfirm={() => { if (confirmOff) apply(confirmOff, false); }} />
  </>;
}
