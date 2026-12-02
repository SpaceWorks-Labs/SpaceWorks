import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, SettingsRow } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";

export const GROUPINGS_SWITCH = "membership.groupings";
export const GROUPING_SCOPED_STAFF_SWITCH = "membership.grouping_scoped_staff";

type Space = { id: number; enabled_features?: string[] };

/** The two decision-960 switches, both off by default. Scoped staff needs groupings; turning groupings off turns it off too. */
export function GroupingsSwitches({ space }: { space: Space }) {
  const client = useQueryClient();
  const features = space.enabled_features ?? [];
  const on = features.includes(GROUPINGS_SWITCH);
  const scopedOn = features.includes(GROUPING_SCOPED_STAFF_SWITCH);
  // UX-B: switching either off widens what grouping-limited staff see, so it is confirmed with that consequence.
  const [confirmOff, setConfirmOff] = useState<string | null>(null);
  const update = useMutation({
    mutationFn: (next: string[]) => staffRequest(`/admin/makerspaces/${space.id}`, { method: "PATCH", body: JSON.stringify({ enabled_features: next }) }),
    onSuccess: () => {
      setConfirmOff(null);
      void client.invalidateQueries({ queryKey: ["makerspace-settings", space.id] });
      void client.invalidateQueries({ queryKey: ["makerspaces"] });
      void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
      void client.invalidateQueries({ queryKey: ["groupings", space.id] });
    },
  });
  const apply = (key: string, checked: boolean) => {
    const without = features.filter(feature => feature !== key && (key !== GROUPINGS_SWITCH || checked || feature !== GROUPING_SCOPED_STAFF_SWITCH));
    update.mutate(checked ? [...without, key] : without);
  };
  const box = (key: string, checked: boolean, label: string) => <label className="flex min-h-11 items-start gap-3 text-sm text-ink">
    <input type="checkbox" className="mt-0.5 h-5 w-5 accent-accent" checked={checked} disabled={update.isPending}
      onChange={event => { if (event.target.checked) apply(key, true); else setConfirmOff(key); }} /><span className="font-semibold">{label}</span></label>;
  return <>
    <SettingsRow label={t`Member groupings`} helper={t`Slice members by dimensions you define, such as region or skill level. Members pick a value when they join, staff can change it, and saved smart groups filter the member list.`}>
      {box(GROUPINGS_SWITCH, on, t`Use member groupings`)}
    </SettingsRow>
    {on ? <SettingsRow label={t`Grouping-scoped staff`} helper={t`Limit a staff member to the members holding chosen grouping values, on top of any unit limit.`}>
      {box(GROUPING_SCOPED_STAFF_SWITCH, scopedOn, t`Allow grouping limits on staff`)}
    </SettingsRow> : null}
    {update.error && !confirmOff ? <ErrorText message={update.error.message} /> : null}
    <ConfirmDialog open={confirmOff !== null} tone="danger" confirmLabel={t`Switch off`} pending={update.isPending} error={update.error}
      title={confirmOff === GROUPINGS_SWITCH ? t`Switch off member groupings?` : t`Switch off grouping limits on staff?`}
      message={confirmOff === GROUPINGS_SWITCH
        ? t`Grouping values, smart groups and every staff grouping limit stop applying. Staff limited to a grouping will see all members. The dimensions and values are kept for when you switch it back on.`
        : t`Staff limited to grouping values will see all members again. Their saved limits are kept for when you switch it back on.`}
      onCancel={() => { setConfirmOff(null); update.reset(); }} onConfirm={() => { if (confirmOff) apply(confirmOff, false); }} />
  </>;
}
