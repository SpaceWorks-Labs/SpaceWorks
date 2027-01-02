import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorText, Field } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { CurrencyChangeDialog, needsCurrencyConfirmation } from "../CurrencyChangeDialog";
import type { MakerspaceProfile } from "../makerspaceProfileForm";
import type { Makerspace } from "../panels/shared";
import type { StepStatus } from "./FirstRunSteps";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Values = { location: string; timezone: string; default_currency: string; support_email: string };

/** Address, time zone, currency and contact email: hours, plans and prices all build on them (persona-fx-setup F2). */
export function PlaceStep({ makerspace, onSaved, onStatus }: { makerspace: Makerspace; onSaved: () => void; onStatus?: (status: StepStatus) => void }) {
  const client = useQueryClient();
  const path = `/admin/makerspace/${makerspace.id}/profile`;
  const profile = useQuery({ queryKey: ["makerspace-profile", makerspace.id], queryFn: () => staffRequest<MakerspaceProfile>(path) });
  const [draft, setDraft] = useState<Partial<Values>>({});
  const stored: Values = { location: makerspace.location ?? "", timezone: profile.data?.timezone ?? "", default_currency: profile.data?.default_currency ?? "", support_email: profile.data?.support_email ?? "" };
  const values = { ...stored, ...draft };
  const set = (patch: Partial<Values>) => setDraft(current => ({ ...current, ...patch }));
  const save = useMutation({
    mutationFn: async (confirmed: boolean) => {
      if (values.location.trim() !== stored.location) {
        await staffRequest<void>(`/admin/makerspaces/${makerspace.id}`, { method: "PATCH", body: JSON.stringify({ location: values.location.trim() }) });
      }
      const body = Object.fromEntries((["timezone", "default_currency", "support_email"] as const)
        .filter(key => values[key].trim() !== stored[key]).map(key => [key, values[key].trim()]));
      return Object.keys(body).length ? staffRequest<MakerspaceProfile>(path, { method: "PATCH", body: JSON.stringify({ ...body, ...(confirmed ? { confirm_reprice: true } : {}) }) }) : null;
    },
    onSuccess: updated => {
      if (updated) client.setQueryData(["makerspace-profile", makerspace.id], updated);
      for (const queryKey of [["setup-state", makerspace.id], ["makerspace-settings", makerspace.id], ["payment-settings", makerspace.id], ["staff", "makerspaces"], ["makerspaces"], ["tenant-bootstrap"]]) {
        void client.invalidateQueries({ queryKey });
      }
      onSaved();
    },
  });
  const { isPending } = save;
  useUnsavedWork(!save.isSuccess && JSON.stringify(values) !== JSON.stringify(stored));
  const blocked = !profile.isSuccess;
  useEffect(() => { onStatus?.({ pending: isPending, blocked }); }, [onStatus, isPending, blocked]);
  if (profile.isPending) return <LogoLoader label={t`Loading your details…`} />;
  if (profile.error) return <ErrorText message={t`Couldn't load these details. Skip this step and set them later in Settings › Profile & location.`} />;
  const errors = placeFieldErrors(needsCurrencyConfirmation(save.error) ? null : save.error, ["location", "timezone", "default_currency", "support_email"]);
  const submit = () => { if (!isPending) save.mutate(false); };
  return <><form id="first-run-step" className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
    <fieldset disabled={isPending} className="grid min-w-0 gap-3">
      <legend className="sr-only">{t`Location, time zone, currency and contact email`}</legend>
      <Field label={t`Address`} error={errors.on("location")}>
        <input className="desk-input w-full" value={values.location} onChange={event => set({ location: event.target.value })} />
      </Field>
      <Field label={t`Time zone`} hint={t`Opening hours, bookings and reminders use it.`} error={errors.on("timezone")}>
        <select className="desk-input w-full" value={values.timezone} onChange={event => set({ timezone: event.target.value })}>
          {profile.data.timezone_choices.map(zone => <option key={zone}>{zone}</option>)}
        </select>
      </Field>
      <Field label={t`Currency`} hint={t`Three letters, such as EUR or INR. Your plans and prices use it.`} error={errors.on("default_currency")}>
        <input className="desk-input w-full" required minLength={3} maxLength={3} pattern="[A-Za-z]{3}" value={values.default_currency.toUpperCase()} onChange={event => set({ default_currency: event.target.value.toLowerCase() })} />
      </Field>
      <Field label={t`Contact email (recommended)`} hint={t`Shown on your public pages. Visitors and data requests reach you here.`} error={errors.on("support_email")}>
        <input className="desk-input w-full" type="email" maxLength={254} value={values.support_email} onChange={event => set({ support_email: event.target.value })} />
      </Field>
    </fieldset>
    {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
  </form>
  <CurrencyChangeDialog error={save.error} pending={isPending} onCancel={() => save.reset()} onConfirm={() => save.mutate(true)} /></>;
}
