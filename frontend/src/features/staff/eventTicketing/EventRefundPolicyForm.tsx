import { t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { BadgePercent } from "lucide-react";
import { LogoLoader } from "../../../components/LogoLoader";
import { Card, ErrorBlock } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { StructuredApiError } from "../../../lib/api";
import { panelField, panelInput } from "../eventPanelStyles";
import { useRefundPolicy, type RefundPolicyInput } from "./staffTicketingApi";
import { NumberInput } from "../../../components/ui/NumberInput";
import { groupedChanges } from "../../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../../lib/useServerDraft";

/** One rule: the switch and its four terms. The words buyers see are separate (screens-04-r4 F1). */
const TERMS = [["enabled", "full_before_minutes", "partial_before_minutes", "partial_percent", "cancellation_fee"]] as const;
type SavedPolicy = NonNullable<ReturnType<typeof useRefundPolicy>["policy"]["data"]>;
const formValues = (data: SavedPolicy): RefundPolicyInput => ({ enabled: data.overridden, policy_text: data.text,
  full_before_minutes: Number(data.terms?.full_before_minutes ?? 1440), partial_before_minutes: Number(data.terms?.partial_before_minutes ?? 0),
  partial_percent: Number(data.terms?.partial_percent ?? 0), cancellation_fee: data.terms?.cancellation_fee ?? "0.00" });

/** G34: this event's own refund policy. Once anything is sold it may only become more generous. */
export function EventRefundPolicyForm({ eventId, disabled = false }: { eventId: number; disabled?: boolean }) {
  const { policy, save } = useRefundPolicy(eventId);
  // Decision 2194: without the saved policy there is no form, so blank terms can never replace it.
  if (!policy.data) return <Card>{policy.error ? <ErrorBlock error={policy.error} onRetry={() => void policy.refetch()} /> : <LogoLoader label={t`Loading the refund policy…`} size={48} className="min-h-24 py-3" />}</Card>;
  return <RefundPolicyForm key={eventId} saved={policy.data} save={save} reload={async () => formValues((await policy.refetch({ throwOnError: true })).data!)} disabled={disabled} />;
}

function RefundPolicyForm({ saved, save, reload, disabled }: { saved: SavedPolicy; reload: () => Promise<RefundPolicyInput>; save: ReturnType<typeof useRefundPolicy>["save"]; disabled: boolean }) {
  const { value: values, loaded, set: setValues, saved: keepLater, changedElsewhere } = useServerDraft(formValues(saved), TERMS);
  const set = <K extends keyof RefundPolicyInput>(key: K, value: RefundPolicyInput[K]) => setValues(current => ({ ...current, [key]: value }));
  const refused = save.error instanceof StructuredApiError && save.error.code === "policy_less_generous";
  // r3 F2: a box emptied and then hidden by the switch cannot be refused by the browser, so it takes the saved value back.
  const body = (): RefundPolicyInput => values.enabled ? values : { ...values, ...Object.fromEntries(Object.entries(formValues(saved))
    .filter(([key]) => Number.isNaN(values[key as keyof RefundPolicyInput]) || (key === "cancellation_fee" && values.cancellation_fee.trim() === ""))) };
  return <Card><form className="grid gap-4" aria-label={t`Refund policy`} onSubmit={event => { event.preventDefault(); const sent = body(); save.mutate(() => groupedChanges(sent, loaded, TERMS, reload), { onSuccess: () => { keepLater(sent); toast(t`Refund policy saved.`); } }); }}>
    <h3 className="title-section flex items-center gap-2"><BadgePercent aria-hidden="true" size={18} />{t`Refund policy for this event`}</h3>
    {saved.locked ? <p className="text-sm text-muted">{t`Tickets have been sold, so this policy can only become more generous.`}</p> : null}
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={values.enabled} disabled={disabled}
      onChange={event => set("enabled", event.target.checked)} />{t`Use this event's own policy instead of the space's`}</label>
    {values.enabled ? <>
      <label className={panelField}>{t`Full refund until (hours before the start)`}<NumberInput className={panelInput} min="0" value={values.full_before_minutes / 60} disabled={disabled}
          onChange={next => set("full_before_minutes", Math.round(next * 60))} /></label>
      <label className={panelField}>{t`Partial refund until (hours before the start)`}<NumberInput className={panelInput} min="0" value={values.partial_before_minutes / 60} disabled={disabled}
          onChange={next => set("partial_before_minutes", Math.round(next * 60))} /></label>
      <label className={panelField}>{t`Partial refund, percent`}<NumberInput className={panelInput} min="0" max="100" value={values.partial_percent} disabled={disabled}
          onChange={next => set("partial_percent", next)} /></label>
      <label className={panelField}>{t`Cancellation fee kept`}<NumberTextInput money className={panelInput} min="0" step="any" value={values.cancellation_fee} disabled={disabled}
          onChange={text => set("cancellation_fee", text)} /></label>
    </> : null}
    <label className={panelField}>{t`Words buyers see before paying`}<textarea className={panelInput} rows={3} maxLength={2000} value={values.policy_text} disabled={disabled}
        onChange={event => set("policy_text", event.target.value)} /></label>
    <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
    {save.error ? <p role="alert" className="text-sm text-danger">{refused ? t`After the first sale the policy can only get more generous.` : save.error.message}</p> : null}
    <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || save.isPending}>{t`Save refund policy`}</button>
  </form></Card>;
}
