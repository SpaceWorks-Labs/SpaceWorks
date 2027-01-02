import { t } from "@lingui/core/macro";
import { useState, type FormEvent } from "react";
import { ErrorText, Field, StatusPill } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionErrorText } from "./ActionDialog";
import { changedOnly, keepTyped } from "../../../lib/keepTyped";
import { groupedChanges } from "../../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../../lib/useServerDraft";
import { useBillingSettings, useSaveBillingSettings, type BillingSettings } from "./plansApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { isRetryable } from "../../../lib/api/errors";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText, typedNumberOrNaN } from "../../../lib/typedNumber";
import { BillingNoticeTemplatesEditor } from "./BillingNoticeTemplates";

const SECRETS = () => [
  ["stripe_secret_key", t`Stripe secret key`, "stripe"], ["stripe_webhook_secret", t`Stripe webhook secret`, "stripe"],
  ["razorpay_key_secret", t`Razorpay key secret`, "razorpay"], ["razorpay_webhook_secret", t`Razorpay webhook secret`, "razorpay"],
] as const;

/** One rule: a space goes read-only this many days after the due date. The provider and its key are not one: the secrets that belong
 *  to them are never shown here, so a whole group could not be put together (screens-04-r4 F1). */
const DRAFT_ENFORCE = [["auto", "grace"]] as const;
const ENFORCE = [["auto_enforce_enabled", "grace_days"]] as const;
const enforceOf = (data: BillingSettings) => ({ auto_enforce_enabled: data.auto_enforce_enabled, grace_days: data.grace_days });

function BillingForm({ data, reload }: { data: BillingSettings; reload: () => Promise<BillingSettings> }) {
  const save = useSaveBillingSettings();
  const enforce = useServerDraft({ auto: data.auto_enforce_enabled, grace: String(data.grace_days) }, DRAFT_ENFORCE);
  const { auto, grace } = enforce.value;
  const { value: provider, loaded: loadedProvider, set: setProvider, saved: savedProvider } = useServerDraft(data.provider);
  const { value: keyId, loaded: loadedKeyId, set: setKeyId, saved: savedKeyId } = useServerDraft(data.razorpay_key_id);
  // Write-only: a secret is sent only when typed here ("" would clear it, so blank fields are left out).
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  // Decision 2273: an emptied box is refused; 0 grace days must be typed (line-web-04b r3 F1).
  const blankGrace = grace.trim() === "";
  const days = parseIntegerDraft(grace, 0);
  const valid = days.value !== null;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (days.value === null || save.isPending) return;
    const graceDays = days.value;
    const typed = Object.fromEntries(Object.entries(secrets).filter(([, value]) => value.trim() !== ""));
    save.mutate(async () => ({
      ...await groupedChanges({ auto_enforce_enabled: auto, grace_days: graceDays },
        { auto_enforce_enabled: enforce.loaded.auto, grace_days: typedNumberOrNaN(enforce.loaded.grace) }, ENFORCE, async () => enforceOf(await reload())),
      ...changedOnly({ provider, razorpay_key_id: keyId.trim() }, { provider: loadedProvider, razorpay_key_id: loadedKeyId.trim() }), ...typed }),
      { onSuccess: () => { setSecrets(now => keepTyped(now, secrets, {})); enforce.saved(enforce.value); savedProvider(provider); savedKeyId(keyId); toast(t`Billing settings saved.`); } });
  };
  return <form className="grid gap-4" aria-label={t`Billing settings`} onSubmit={submit} noValidate>
    <p className="flex flex-wrap items-center gap-2 text-sm text-ink">{t`Online billing switch (set on the server):`}<StatusPill label={data.online_billing_switch ? t`On` : t`Off`} tone={data.online_billing_switch ? "success" : "neutral"} /></p>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={auto} onChange={event => enforce.set(current => ({ ...current, auto: event.target.checked }))} />{t`Make a space read-only when an invoice is overdue past its grace period (trials always end read-only)`}
    </label>
    <Field label={t`Grace days after the due date`} className="max-w-xs" error={blankGrace ? t`Enter the grace days. Use 0 for none.` : days.error ?? undefined}>
      <input className="desk-input" type="number" min={0} value={shownBoxText(grace)} onChange={event => { const text = boxText(event.target); enforce.set(current => ({ ...current, grace: text })); }} />
    </Field>
    <Field label={t`Payment provider`} className="max-w-xs">
      <select className="desk-input" value={provider} onChange={event => setProvider(event.target.value as BillingSettings["provider"])}>
        <option value="">{t`None`}</option><option value="stripe">{t`Stripe`}</option><option value="razorpay">{t`Razorpay`}</option>
      </select>
    </Field>
    {provider === "razorpay" ? <Field label={t`Razorpay key ID`} className="max-w-md">
      <input className="desk-input" autoComplete="off" value={keyId} onChange={event => setKeyId(event.target.value)} />
    </Field> : null}
    {SECRETS().filter(([, , owner]) => owner === provider).map(([key, label]) => <Field key={key} label={label} className="max-w-md"
      hint={data[`${key}_set` as keyof BillingSettings] ? t`Saved. Type a new value to replace it.` : t`Not set.`}>
      <input className="desk-input" type="password" autoComplete="new-password" value={secrets[key] ?? ""}
        onChange={event => setSecrets(current => ({ ...current, [key]: event.target.value }))} />
    </Field>)}
    <ChangedElsewhereNote show={enforce.changedElsewhere && !save.isPending} />
    {save.error ? <p role="alert" className="text-sm text-danger">{actionErrorText(save.error)}</p> : null}
    <button type="submit" className="desk-button-primary w-full sm:w-fit" disabled={!valid || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save billing settings`}</button>
  </form>;
}

const NO_TEMPLATES = {};

export function BillingSettingsSection() {
  const settings = useBillingSettings();
  if (settings.isLoading) return <LogoLoader size={48} className="min-h-24 py-3" />;
  if (settings.isError || !settings.data) return <ErrorText resource={t`billing settings`} onRetry={isRetryable(settings.error) ? () => { void settings.refetch(); } : undefined} />;
  return <div className="grid gap-6">
    <BillingForm data={settings.data} reload={async () => (await settings.refetch({ throwOnError: true })).data!} />
    <BillingNoticeTemplatesEditor templates={settings.data.notice_templates ?? NO_TEMPLATES} />
  </div>;
}
