import { t } from "@lingui/core/macro";
import { useMemo } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useStaffGet } from "./panels/shared";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsQueryState } from "./SettingsQueryState";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useServerDraft } from "../../lib/useServerDraft";
import { changedOnly } from "../../lib/keepTyped";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";

export type ReservationPolicy = { pickup_window_hours: number; reservation_max_days_ahead: number; waitlist_offer_hours: number };

type PolicyField = keyof ReservationPolicy;
// P7-F4: labels and hints are Lingui messages, built per render so a locale switch applies.
const FIELDS = (): readonly (readonly [PolicyField, string, string | undefined])[] => [
  ["pickup_window_hours", t`Hours to collect an accepted request`, t`0 = accepted requests never expire.`],
  ["reservation_max_days_ahead", t`How far ahead members may book a collection (days)`, undefined],
  ["waitlist_offer_hours", t`Hours a waitlist offer is held`, t`After this the items go to the next person waiting.`],
];
const FIELD_KEYS: PolicyField[] = ["pickup_window_hours", "reservation_max_days_ahead", "waitlist_offer_hours"];
// r2 F3: the server's limits (hardware_requests/models_loans.py), so a value it would refuse is caught here.
const LIMITS: Record<PolicyField, readonly [number, number]> = { pickup_window_hours: [0, 720], reservation_max_days_ahead: [1, 365], waitlist_offer_hours: [1, 336] };
type PolicyDraft = Record<PolicyField, string>;
const toDraft = (policy: ReservationPolicy): PolicyDraft =>
  ({ pickup_window_hours: String(policy.pickup_window_hours), reservation_max_days_ahead: String(policy.reservation_max_days_ahead), waitlist_offer_hours: String(policy.waitlist_offer_hours) });

export const reservationPolicyKey = (makerspaceId: number) => ["staff", "loan-reservation-policy", makerspaceId];

/** Pickup deadlines, how far ahead a collection can be booked, and how long a waitlist offer is held. */
export function LoanReservationPolicySettings({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const path = `/admin/makerspace/${makerspaceId}/loan-reservation-policy`;
  const query = useStaffGet<ReservationPolicy>(reservationPolicyKey(makerspaceId), path);
  // P7-F2: the boxes hold text, so an emptied box stays empty and is refused, never saved as 0
  // (0 hours means "never expire" here, a permissive policy that needs a typed 0).
  // r3 F4: a refetch never replaces typed boxes; untouched ones follow the server.
  const server = useMemo(() => query.data ? toDraft(query.data) : null, [query.data]);
  const { value: form, loaded, set: setForm, reset, saved, changedElsewhere } = useServerDraft<PolicyDraft | null>(server);
  const save = useMutation({
    mutationFn: (value: Partial<ReservationPolicy>) => staffRequest<ReservationPolicy>(path, { method: "PUT", body: JSON.stringify(value) }),
    onSuccess: data => { client.setQueryData(reservationPolicyKey(makerspaceId), data); },
  });
  const parsed = form ? Object.fromEntries(FIELD_KEYS.map(field => [field, parseIntegerDraft(form[field], ...LIMITS[field])])) as Record<PolicyField, ReturnType<typeof parseIntegerDraft>> : null;
  const invalid = Boolean(parsed && FIELD_KEYS.some(field => parsed[field].error));
  const dirty = Boolean(form && server && JSON.stringify(form) !== JSON.stringify(server));
  const submit = () => {
    if (!form || !parsed || invalid || !dirty || save.isPending) return;
    const sent = form;
    // r4 F5: only the boxes typed here are sent (the PUT is partial), so a colleague's change to another box stays.
    const changed = Object.keys(changedOnly(form, loaded ?? form)) as PolicyField[];
    save.mutate(Object.fromEntries(changed.map(field => [field, parsed[field].value])) as Partial<ReservationPolicy>,
      { onSuccess: data => { if (sent) saved(sent, toDraft(data)); } });
  };
  const errors = placeFieldErrors(save.error, FIELD_KEYS);
  return <SettingsQueryState query={query} resource={t`pickup and waitlist timing`}>{form ? <SettingsRow label={t`Pickup and waitlist timing`}
    helper={t`Applies when Pickup windows, Loan reservations or the Loan waitlist are switched on in Features.`}>
    <form className="@container grid gap-3 rounded-md border border-line p-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <div className="grid gap-3 @md:grid-cols-3">
        {FIELDS().map(([field, label, hint]) => <Field key={field} label={label} hint={hint} error={parsed?.[field].error ?? errors.on(field)}>
          <input className="desk-input" type="number" required min={LIMITS[field][0]} max={LIMITS[field][1]} step={1} value={form[field]} disabled={save.isPending}
            onChange={event => { const typed = event.target.value; setForm(now => now && { ...now, [field]: typed }); }} />
        </Field>)}
      </div>
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      <div><SettingsEditorActions dirty={dirty} onDiscard={reset} pending={save.isPending} disabled={save.isPending || invalid} /></div>
      {errors.general ? <ErrorText message={errors.general} onRetry={dirty && isRetryable(save.error) ? submit : undefined} /> : null}
      {save.isSuccess && !dirty ? <LiveStatus className="text-sm text-muted">{t`Pickup and waitlist timing saved.`}</LiveStatus> : null}
    </form></SettingsRow> : null}</SettingsQueryState>;
}
