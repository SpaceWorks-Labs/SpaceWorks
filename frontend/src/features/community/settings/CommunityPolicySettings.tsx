import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, SettingsActions, SettingsRow } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { communityKeys, communityStaffApi, type CommunityPolicy } from "../api";
import { ChangedElsewhereNote } from "../../../components/ui/ChangedElsewhereNote";
import { groupedChanges, saveBody, type SaveBody } from "../../../lib/groupedChanges";
import { changedKeys } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { currencyExponent } from "../../../lib/money";
import { amountProblem, normalizeDecimalAmount, typedAmount } from "../../../lib/decimalAmount";
import { LogoLoader } from "../../../components/LogoLoader";
import { CommitNumberBox } from "../../../components/ui/CommitNumber";
import { MemberEmailOffNote } from "../../staff/MemberEmailOffNote";

type Flags = { minors: boolean; volunteer: boolean; joinFunnel: boolean };
/** Mirrors backend `community_policy.MIN_VOLUNTEER_MINUTES_PER_CREDIT`. */
const MIN_VOLUNTEER_MINUTES = 15;
/** One price: this many minutes earn this credit (screens-04-r5 F1). */
const CREDIT = [["volunteer_minutes_per_credit", "volunteer_credit_kind", "volunteer_credit_amount", "volunteer_credit_days"]] as const;

/**
 * Settings › Community (decision 223 k): minors, volunteer credit and the join follow-up. Each
 * group shows only while its capability is on; the server refuses a change to a switched-off one.
 */
export function CommunityPolicySettings({ makerspaceId, flags }: { makerspaceId: number; flags: Flags }) {
  const client = useQueryClient();
  const key = communityKeys.policy(makerspaceId);
  const policy = useQuery({ queryKey: key, queryFn: () => communityStaffApi.policy(makerspaceId) });
  const { value: draft, loaded, set: setDraft, saved, reset, changedElsewhere } = useServerDraft<CommunityPolicy | null>(policy.data ?? null, CREDIT);
  const save = useMutation({
    mutationFn: async (next: SaveBody<CommunityPolicy>) => communityStaffApi.savePolicy(makerspaceId, await saveBody(next)),
    onMutate: () => draft,
    onSuccess: (data, _next, sent) => { client.setQueryData(key, data); saved(sent, data); },
  });
  const changed = draft && loaded ? [...changedKeys(draft, loaded)] : [];
  const set = <K extends keyof CommunityPolicy>(field: K, value: CommunityPolicy[K]) => draft && setDraft({ ...draft, [field]: value });
  const errors = placeFieldErrors(save.error, draft && loaded ? [...changedKeys(draft, loaded, CREDIT)] : [], save.error ? guestErrorText(save.error) : "");
  const amountChanged = changed.includes("volunteer_credit_amount");
  const currency = policy.data?.currency ?? "usd";
  const normalizedAmount = normalizeDecimalAmount(draft?.volunteer_credit_amount ?? "", currencyExponent(currency));
  const amountError = amountChanged && normalizedAmount === null ? amountProblem(currency) : undefined;
  // The server takes 0 (conversion off) or at least MIN_VOLUNTEER_MINUTES (line-spaces-03-r2 O3); say so here.
  const minutes = Number(draft?.volunteer_minutes_per_credit ?? 0);
  const minutesError = changed.includes("volunteer_minutes_per_credit") && minutes > 0 && minutes < MIN_VOLUNTEER_MINUTES
    ? t({ id: "community.policy.volunteerMinutesMinimum", message: `Use 0 to turn conversion off, or at least ${MIN_VOLUNTEER_MINUTES} minutes per credit.` }) : undefined;
  const submit = () => {
    if (!draft || !loaded || !changed.length || save.isPending || amountError || minutesError) return;
    const next = { ...draft, volunteer_credit_amount: amountChanged ? normalizedAmount! : draft.volunteer_credit_amount };
    save.mutate(() => groupedChanges(next, loaded, CREDIT, async () => (await policy.refetch({ throwOnError: true })).data!));
  };
  const check = (field: keyof CommunityPolicy, label: string) => <Field label={label} error={errors.on(field)}>
    <input type="checkbox" role="switch" className="h-5 w-5 accent-accent" checked={Boolean(draft?.[field])} onChange={(event) => set(field, event.target.checked as never)} /></Field>;
  const num = (field: keyof CommunityPolicy, label: string, suffix: string, max?: number, error?: string) => <Field label={label} hint={suffix} error={error ?? errors.on(field)}>
    <CommitNumberBox live className="desk-input w-28" min={0} max={max} value={Number(draft?.[field] ?? 0)}
      onCommit={(value) => set(field, value as never)} /></Field>;
  return <>
    {policy.isLoading ? <LogoLoader label={t`Loading community settings…`} size={48} className="min-h-16 py-3" /> : null}
    {policy.isError ? <ErrorText message={guestErrorText(policy.error)}
      onRetry={isRetryable(policy.error) ? () => void policy.refetch() : undefined} /> : null}
    {draft && !policy.isError ? <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      {flags.minors ? <>
        <SettingsRow label={t`Minors`} helper={t`People under the adult age need a guardian's signed consent before they join, register, visit, borrow or use machines.`}>
          <div className="grid gap-3">
            {check("minors_admitted", t`Admit people under the adult age`)}
            {num("minors_minimum_age", t`Minimum age`, t`minimum age`, 17)}
            {num("adult_age", t`Adult age`, t`adult age (age of majority)`, 21)}
          </div>
        </SettingsRow>
        <SettingsRow label={t`What minors may do`} helper={t`Consent is valid for the number of days set here, then the guardian signs again.`}>
          <div className="grid gap-3">
            {check("guardian_must_be_present", t`A guardian must be checked in with them`)}
            {check("minors_may_borrow", t`Minors may borrow items`)}
            {check("minors_may_use_machines", t`Minors may use machines`)}
            {num("consent_valid_days", t`Consent valid for`, t`days a consent stays valid`)}
          </div>
        </SettingsRow>
      </> : null}
      {flags.volunteer ? <SettingsRow label={t`Volunteer credit`} helper={t`Approved volunteer minutes turn into a credit on the member's next membership charge. 0 minutes turns conversion off.`}>
        <div className="grid gap-3">
          {num("volunteer_minutes_per_credit", t`Minutes per credit`, t({ id: "community.policy.volunteerMinutesHint", message: `volunteer minutes earn one credit (0, or ${MIN_VOLUNTEER_MINUTES} or more)` }), undefined, minutesError)}
          <Field label={t`Each credit is`} error={errors.on("volunteer_credit_kind")}>
            <select className="desk-input w-full" value={draft.volunteer_credit_kind} onChange={(event) => set("volunteer_credit_kind", event.target.value as CommunityPolicy["volunteer_credit_kind"])}>
              <option value="discount">{t`A discount amount`}</option><option value="free_days">{t`Free days on the next term`}</option></select></Field>
          {draft.volunteer_credit_kind === "discount"
            ? <Field label={t`Discount per credit (in the space's currency)`} error={amountError ?? errors.on("volunteer_credit_amount")}>
              <input className="desk-input w-32" inputMode="decimal" value={amountChanged ? draft.volunteer_credit_amount : typedAmount(draft.volunteer_credit_amount, currencyExponent(currency))} onChange={(event) => set("volunteer_credit_amount", event.target.value)} /></Field>
            : num("volunteer_credit_days", t`Free days per credit`, t`free days per credit`, 366)}
        </div>
      </SettingsRow> : null}
      {flags.joinFunnel ? <SettingsRow label={t`Join follow-up`} helper={t`After an event, attendees who are not members get one opt-in invitation to join.`}>
        <div className="grid gap-3">
          {check("join_followup_enabled", t`Send the follow-up`)}
          {num("join_followup_delay_hours", t`Hours after the event`, t`hours after the event ends`)}
          <MemberEmailOffNote makerspaceId={makerspaceId} family="members" />
        </div>
      </SettingsRow> : null}
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {errors.general ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? submit : undefined} /> : null}
      {changed.length ? <SettingsActions disabled={Boolean(amountError)} pending={save.isPending} onDiscard={() => { save.reset(); reset(); }} /> : null}
    </form> : null}
  </>;
}
