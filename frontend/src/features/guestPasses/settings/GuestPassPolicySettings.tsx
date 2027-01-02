import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, SettingsActions, SettingsRow, SettingsSection } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { boxText, readTypedNumber } from "../../../lib/typedNumber";
import { guestErrorText, guestKeys, guestStaffApi, type GuestPassPolicy } from "../api";
import { BORROW_MODES, MACHINE_MODES, borrowModeLabel, machineModeLabel } from "../labels";
import { LogoLoader } from "../../../components/LogoLoader";

/** EV-25: the waiver switches are edited in Settings › Visitor waiver (reachable with passes off), so this form never sends them. */
const WAIVER_FIELDS = new Set<string>(["waiver_required_on_site", "waiver_gate_without_passes"]);
const withoutWaiver = (policy: GuestPassPolicy): Partial<GuestPassPolicy> =>
  Object.fromEntries(Object.entries(policy).filter(([field]) => !WAIVER_FIELDS.has(field)));

/** Settings › Guest passes: how guests may borrow, use machines and be sponsored (223 c, d, f, i, j). */
export function GuestPassPolicySettings({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const key = guestKeys.policy(makerspaceId);
  const policy = useQuery({ queryKey: key, queryFn: () => guestStaffApi.policy(makerspaceId) });
  // Shares its policy row with the visitor waiver form below: a save there must not replace what is typed here (screens-07 F6).
  const { value: draft, loaded, set: setDraft, saved, reset } = useServerDraft<GuestPassPolicy | null>(policy.data ?? null);
  const save = useMutation({
    mutationFn: (next: GuestPassPolicy) => guestStaffApi.savePolicy(makerspaceId, changedOnly(withoutWaiver(next), withoutWaiver(loaded ?? next))),
    onSuccess: (data, sent) => { client.setQueryData(key, data); saved(sent, data); setTyped({}); },
  });
  // r4 F4 (decision 2326): a box keeps what was typed; an emptied required count or unreadable text is named
  // at the box and stops the save, never saved as 0 or as "no limit".
  const [typed, setTyped] = useState<Partial<Record<keyof GuestPassPolicy, { text: string; optional: boolean }>>>({});
  const problemOf = ({ text, optional }: { text: string; optional: boolean }) => {
    const read = readTypedNumber(text);
    return read.state === "empty" ? optional ? undefined : t`Enter a number. Use 0 for none.`
      : read.state === "unreadable" || read.value < 0 ? t`Enter a whole number of 0 or more.` : undefined;
  };
  const problems = Object.values(typed).some(entry => entry && problemOf(entry));
  const dirty = Boolean(draft && policy.data && JSON.stringify(withoutWaiver(draft)) !== JSON.stringify(withoutWaiver(policy.data)));
  const submit = () => { if (draft && dirty && !problems && !save.isPending) save.mutate(draft); };
  const errors = placeFieldErrors(save.error, Object.keys(draft ? withoutWaiver(draft) : {}), save.error ? guestErrorText(save.error) : "");
  const set = <K extends keyof GuestPassPolicy>(field: K, value: GuestPassPolicy[K]) => draft && setDraft({ ...draft, [field]: value });
  const toggle = (field: "sponsor_must_be_present", label: string) =>
    <Field label={label} error={errors.on(field)}><input type="checkbox" role="switch" className="h-5 w-5 accent-accent"
      checked={Boolean(draft?.[field])} onChange={(event) => set(field, event.target.checked)} /></Field>;
  const type = (field: keyof GuestPassPolicy, text: string, optional: boolean) => {
    setTyped(current => ({ ...current, [field]: { text, optional } }));
    const read = readTypedNumber(text);
    if (read.state === "number" && read.value >= 0) set(field, read.value as never);
    else if (read.state === "empty" && optional) set(field, null as never);
  };
  const number = (field: keyof GuestPassPolicy, label: string, hint: string, optional = false) => {
    const entry = typed[field];
    return <Field label={label} hint={hint} error={(entry && problemOf(entry)) || errors.on(field)}><input className="desk-input w-32" type="number" min={0}
      value={entry ? entry.text.replace("\u0000", "") : draft?.[field] === null ? "" : String(draft?.[field] ?? "")}
      placeholder={optional ? t`No limit` : undefined} onChange={(event) => type(field, boxText(event.target), optional)} /></Field>;
  };

  return <SettingsSection title={t`Guest pass rules`} description={t`Live passes keep the rules they were issued with; changes apply to new passes.`}>
    {policy.isLoading ? <LogoLoader label={t`Loading guest pass rules…`} size={48} className="min-h-16 py-3" /> : null}
    {policy.isError ? <ErrorText message={guestErrorText(policy.error)}
      onRetry={isRetryable(policy.error) ? () => void policy.refetch() : undefined} /> : null}
    {draft && !policy.isError ? <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <SettingsRow label={t`Guest borrowing`} helper={t`On site only: items are due back by the end of the pass. Full borrowing always takes a deposit.`}>
        <Field label={t`Guest borrowing`} error={errors.on("guest_borrowing_mode")}><select className="desk-input w-full" value={draft.guest_borrowing_mode} onChange={(event) => set("guest_borrowing_mode", event.target.value as GuestPassPolicy["guest_borrowing_mode"])}>
          {BORROW_MODES.map((mode) => <option key={mode} value={mode}>{borrowModeLabel(mode)}</option>)}</select></Field>
      </SettingsRow>
      <SettingsRow label={t`Guest machine use`} helper={t`Supervised: only inside an instructor's session. After access: once the machine's manager has given the guest access to that machine.`}>
        <Field label={t`Guest machine use`} error={errors.on("guest_machine_mode")}><select className="desk-input w-full" value={draft.guest_machine_mode} onChange={(event) => set("guest_machine_mode", event.target.value as GuestPassPolicy["guest_machine_mode"])}>
          {MACHINE_MODES.map((mode) => <option key={mode} value={mode}>{machineModeLabel(mode)}</option>)}</select></Field>
      </SettingsRow>
      <SettingsRow label={t`Who pays for a sponsored guest's lost or damaged items`} helper={t`Either way the sponsor is told, and an incident is noted on the sponsor's record.`}>
        <Field label={t`Liability for sponsored guests`} error={errors.on("sponsored_liability")}><select className="desk-input w-full" value={draft.sponsored_liability} onChange={(event) => set("sponsored_liability", event.target.value as GuestPassPolicy["sponsored_liability"])}>
          <option value="guest">{t`The guest, as the accountable borrower`}</option><option value="sponsor">{t`The sponsoring member`}</option></select></Field>
      </SettingsRow>
      <SettingsRow label={t`Walk-in and door registration creates`} helper={t`A non-member registered at the door or desk gets a guest pass for the day, or a full membership as before.`}>
        <Field label={t`Walk-in registration creates`} error={errors.on("walk_in_registration_creates")}><select className="desk-input w-full" value={draft.walk_in_registration_creates} onChange={(event) => set("walk_in_registration_creates", event.target.value as GuestPassPolicy["walk_in_registration_creates"])}>
          <option value="guest_pass">{t`A guest pass`}</option><option value="membership">{t`A full membership`}</option></select></Field>
      </SettingsRow>
      <SettingsRow label={t`Sponsoring members`} helper={t`Who may bring a guest, and how many at once.`}>
        <div className="grid gap-3">
          {toggle("sponsor_must_be_present", t`The member must be checked in`)}
          {number("sponsor_min_tenure_days", t`Days of membership before bringing guests`, t`days of membership first`)}
          {number("max_concurrent_guests_per_sponsor", t`Guests per member at once`, t`guests per member at once`)}
        </div>
      </SettingsRow>
      <SettingsRow label={t`Visits and joining`} helper={t`After this many visits in 30 days a guest is invited to join. A visit limit refuses further passes until they join.`}>
        <div className="grid gap-3">
          {number("visits_before_join_prompt", t`Visits before the join prompt`, t`visits before suggesting membership`)}
          {number("hard_visit_cap", t`Visit limit`, t`visit limit (blank for none)`, true)}
          {number("day_pass_daily_cap", t`Day passes per day`, t`day passes sold per day (blank for no limit)`, true)}
        </div>
      </SettingsRow>
      {errors.general ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? submit : undefined} /> : null}
      {dirty || problems ? <SettingsActions pending={save.isPending} disabled={problems} onDiscard={() => { save.reset(); reset(); setTyped({}); }} /> : null}
    </form> : null}
  </SettingsSection>;
}
