import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock, SettingsRow } from "../../../components/ui";
import { changeFeatures } from "../modules/useModuleSwitches";
import { agreeTo, freshLimitedStaff, liftsStaffLimits, limitReleaseText, UNIT_SCOPED_STAFF_SWITCH, UNITS_SWITCH, useLimitedStaff } from "./limitRelease";

type Space = { id: number; enabled_features?: string[] };

/**
 * The two O-B1 switches, both off by default. Unit-scoped staff needs units, so it is offered only
 * while units are on, and turning units off also turns it off (the server lifts every narrowing).
 * Switching off hides every unit screen and keeps the data. Either switch lifts the limit on staff, who then
 * see every member, so switching off asks first and says who gains access (decision 2200).
 */
export function UnitSwitchesSettings({ space }: { space: Space }) {
  const client = useQueryClient();
  const features = space.enabled_features ?? [];
  const unitsOn = features.includes(UNITS_SWITCH);
  const scopedOn = features.includes(UNIT_SCOPED_STAFF_SWITCH);
  const [confirmOff, setConfirmOff] = useState<string | null>(null);
  const limitedStaff = useLimitedStaff(space.id, scopedOn);
  const ask = useMutation({ mutationFn: async (key: string) => { if (scopedOn) await freshLimitedStaff(client, space.id); return key; }, onSuccess: setConfirmOff });
  const update = useMutation({
    mutationFn: ({ key, on }: { key: string; on: boolean }) => {
      const remove = key === UNITS_SWITCH ? [key, UNIT_SCOPED_STAFF_SWITCH] : [key];
      return changeFeatures(space.id, on ? { add: [key] } : { remove, confirmStaffLimits: agreeTo(["units"], limitedStaff) });
    },
    onSuccess: () => {
      setConfirmOff(null);
      void client.invalidateQueries({ queryKey: ["makerspace-settings", space.id] });
      void client.invalidateQueries({ queryKey: ["makerspaces"] });
      void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
      void client.invalidateQueries({ queryKey: ["member-units", space.id] });
      void client.invalidateQueries({ queryKey: ["modules", space.id] });
    },
    // Someone else gains access than the question said: it is asked again with the names of now.
    onError: error => { if (liftsStaffLimits(error)) void client.invalidateQueries({ queryKey: ["modules", space.id] }); },
  });
  const toggle = (key: string, on: boolean) => {
    if (update.isPending || ask.isPending) return;
    if (on) update.mutate({ key, on });
    else { update.reset(); ask.mutate(key); }
  };
  const effect = scopedOn ? limitReleaseText(["units"], limitedStaff) : "";
  const kept = confirmOff === UNITS_SWITCH
    ? t`Every unit screen is hidden. The units and who belongs to them are kept for when you switch this back on.`
    : t`The limits you saved are kept for when you switch this back on.`;
  const box = (key: string, checked: boolean, label: string, disabled = false) => <label className="flex min-h-11 items-start gap-3 text-sm text-ink">
    <input type="checkbox" className="mt-0.5 h-5 w-5 accent-accent" checked={checked} disabled={disabled || update.isPending || ask.isPending}
      onChange={event => toggle(key, event.target.checked)} /><span className="font-semibold">{label}</span></label>;
  return <>
    <SettingsRow label={t`Member units`} helper={t`Group members into areas, districts, chapters or branches inside this space, up to four named levels. Plans can be limited to units and each unit can have its own payment instructions.`}>
      {box(UNITS_SWITCH, unitsOn, t`Use member units`)}
    </SettingsRow>
    {unitsOn ? <SettingsRow label={t`Unit-scoped staff`} helper={t`Limit a staff member to the members of one unit and the units beneath it. Set the limit on each person under Staff & roles.`}>
      {box(UNIT_SCOPED_STAFF_SWITCH, scopedOn, t`Allow unit limits on staff`)}
    </SettingsRow> : null}
    <ErrorBlock error={confirmOff ? null : ask.error ?? update.error} onRetry={() => {
      if (ask.error) ask.mutate(ask.variables!); else if (update.variables) update.mutate(update.variables); }} />
    <ConfirmDialog open={confirmOff !== null} tone="danger" confirmLabel={t`Switch off`} pending={update.isPending} error={update.error}
      title={confirmOff === UNITS_SWITCH ? t`Switch off member units?` : t`Switch off unit limits on staff?`}
      message={effect ? `${effect} ${kept}` : kept}
      onCancel={() => { setConfirmOff(null); update.reset(); }} onConfirm={() => { if (confirmOff) update.mutate({ key: confirmOff, on: false }); }} />
  </>;
}
