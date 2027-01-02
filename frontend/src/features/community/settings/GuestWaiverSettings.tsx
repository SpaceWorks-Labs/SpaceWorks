import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, SettingsActions, SettingsRow } from "../../../components/ui";
import { guestErrorText, guestKeys, guestStaffApi, type GuestPassPolicy } from "../../guestPasses/api";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { groupedChanges } from "../../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../../lib/useServerDraft";

type Waiver = Pick<GuestPassPolicy, "waiver_required_on_site" | "waiver_gate_without_passes">;
/** One rule: "also without guest passes" only counts while the waiver is required (screens-04-r4 F1). */
const GATE = [["waiver_required_on_site", "waiver_gate_without_passes"]] as const;
const pick = (policy: GuestPassPolicy): Waiver =>
  ({ waiver_required_on_site: policy.waiver_required_on_site, waiver_gate_without_passes: policy.waiver_gate_without_passes });

/**
 * EV-25 (decision 226(a), open item B12): the non-member waiver gate lives outside the Guest passes
 * section, so a space can keep (or set) it while guest passes are off. It shares the guest-pass policy
 * row and sends a partial PATCH with only the two waiver switches.
 */
export function GuestWaiverSettings({ makerspaceId, passesOn }: { makerspaceId: number; passesOn: boolean }) {
  const client = useQueryClient();
  const key = guestKeys.policy(makerspaceId);
  const policy = useQuery({ queryKey: key, queryFn: () => guestStaffApi.policy(makerspaceId) });
  // Shares its policy row with the guest pass rules: a save there must not replace what is typed here (screens-07 F6).
  const { value: draft, loaded, set: setDraft, saved, reset, changedElsewhere } = useServerDraft<Waiver | null>(policy.data ? pick(policy.data) : null, GATE);
  const save = useMutation({
    mutationFn: async (next: Waiver) => guestStaffApi.savePolicy(makerspaceId, loaded
      ? await groupedChanges(next, loaded, GATE, async () => pick((await policy.refetch({ throwOnError: true })).data!)) : next),
    onSuccess: (data, sent) => { client.setQueryData(key, data); saved(sent, pick(data)); },
  });
  const dirty = Boolean(draft && policy.data && JSON.stringify(draft) !== JSON.stringify(pick(policy.data)));
  const submit = () => { if (draft && dirty && !save.isPending) save.mutate(draft); };
  const errors = placeFieldErrors(save.error, ["waiver_required_on_site", ...(draft?.waiver_required_on_site ? ["waiver_gate_without_passes"] : [])],
    save.error ? guestErrorText(save.error) : "");
  const toggle = (field: keyof Waiver, label: string) =>
    <Field label={label} error={errors.on(field)}><input type="checkbox" role="switch" className="h-5 w-5 accent-accent"
      checked={Boolean(draft?.[field])} onChange={(event) => draft && setDraft({ ...draft, [field]: event.target.checked })} /></Field>;

  return <>
    {policy.isLoading ? <LogoLoader label={t`Loading the waiver rule…`} size={48} className="min-h-16 py-3" /> : null}
    {policy.isError ? <div role="alert" className="flex flex-wrap items-center gap-3 py-4 text-sm text-danger">
      {guestErrorText(policy.error)}
      {isRetryable(policy.error) ? <button type="button" className="desk-button" onClick={() => void policy.refetch()}>{t`Try again`}</button> : null}</div> : null}
    {draft && !policy.isError ? <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <SettingsRow label={t`Waiver before a guest is on site`} helper={t`Guests accept the current waiver on their phone or at the desk before checking in.`}>
        <div className="grid gap-3">
          {toggle("waiver_required_on_site", t`Require the waiver`)}
          {draft.waiver_required_on_site ? toggle("waiver_gate_without_passes", passesOn
            ? t`Keep asking for the waiver if guest passes are switched off`
            : t`Ask for the waiver while guest passes are off`) : null}
        </div>
      </SettingsRow>
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {errors.general ? <ErrorText message={errors.general}
        onRetry={save.error && isRetryable(save.error) ? submit : undefined} /> : null}
      {dirty ? <SettingsActions pending={save.isPending} onDiscard={() => { save.reset(); reset(); }} /> : null}
    </form> : null}
  </>;
}
