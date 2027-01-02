import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogoLoader } from "../../components/LogoLoader";
import { ActionControl, ErrorBlock, ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { typedNumberOrNaN } from "../../lib/typedNumber";
import { anthiasKeys, NOW_SECTIONS, nowConfigApi, type NowConfig, type NowSection } from "./anthiasApi";
import type { DisplayPrivacy } from "./api";
import { privacyLabel } from "./DisplayConfigFields";
import { PanelOrderEditor } from "./PanelOrderEditor";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { changedOnly } from "../../lib/keepTyped";
import { useServerDraft } from "../../lib/useServerDraft";

export const nowSectionLabel = (key: NowSection): string => ({ here_now: t`Here now`, machines: t`Machines now`, events: t`Events calendar`,
  public_stats: t`Public stats`, opening_hours: t`Opening hours` })[key];

const bodyOf = ({ sections, privacy, refresh }: { sections: NowSection[]; privacy: DisplayPrivacy; refresh: string }) =>
  ({ sections, privacy, refresh_seconds: typedNumberOrNaN(refresh) });

function Form({ makerspaceId, initial }: { makerspaceId: number; initial: NowConfig }) {
  const client = useQueryClient();
  const form = useServerDraft({ sections: initial.sections, privacy: initial.privacy as DisplayPrivacy, refresh: String(initial.refresh_seconds) });
  const { sections, privacy, refresh } = form.value;
  const set = (patch: Partial<typeof form.value>) => form.set(current => ({ ...current, ...patch }));
  const save = useMutation({ mutationFn: () => nowConfigApi.put(makerspaceId, changedOnly(bodyOf(form.value), bodyOf(form.loaded))),
    onMutate: () => form.value,
    onSuccess: async (_data, _sent, sent) => {
      await Promise.all([client.invalidateQueries({ queryKey: anthiasKeys.nowConfig(makerspaceId) }),
        client.invalidateQueries({ queryKey: ["space-now"], predicate: query => query.queryKey[2] === "config" })]);
      form.saved(sent);
    } });
  const errors = placeFieldErrors(save.error, ["privacy", "refresh_seconds"]);
  const noSections = sections.length === 0;
  // P4-F12: an empty or out-of-range refresh is caught here, never sent as Number("") = 0. line-web-04b-r5: the text is
  // kept as typed and read whole, so "1.5" is refused rather than cut to 15.
  const refreshProblem = parseIntegerDraft(refresh, 10, 600).error ?? undefined;
  return <div className="grid gap-3 sm:grid-cols-2">
    <PanelOrderEditor legend={t`Sections, in order`} all={NOW_SECTIONS} value={sections} label={nowSectionLabel} onChange={next => set({ sections: next })} />
    <div className="grid content-start gap-3">
      <Field label={t`Who Here now shows`} error={errors.on("privacy")} hint={t`Never shows more than a visitor could see before.`}>
        <select className="desk-input" value={privacy} onChange={(e) => set({ privacy: e.target.value as DisplayPrivacy })}>
          {(["profiles", "first_names", "counts"] as const).map((p) => <option key={p} value={p}>{privacyLabel(p)}</option>)}</select></Field>
      <Field label={t`Refresh every (seconds)`} error={errors.on("refresh_seconds") ?? refreshProblem} hint={t`Between 10 and 600.`}>
        <input className="desk-input" inputMode="numeric" value={refresh} onChange={(e) => set({ refresh: e.target.value })} /></Field>
    </div>
    {noSections ? <LiveStatus className="text-sm text-danger">{t`Choose at least one section, or turn the public page off.`}</LiveStatus>
      : errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) ? () => save.mutate() : undefined} /> : null}
    <div><ActionControl primary action={{ label: t`Save page settings`, pending: save.isPending, disabled: noSections || Boolean(refreshProblem), onClick: () => save.mutate() }} /></div>
  </div>;
}

/** The space's public "now" page: which sections show, in what order, and how private Here now is. */
export function PublicPageSettings({ makerspaceId }: { makerspaceId: number }) {
  const query = useQuery({ queryKey: anthiasKeys.nowConfig(makerspaceId), queryFn: () => nowConfigApi.get(makerspaceId) });
  return <div className="grid gap-3">
    <h3 className="text-base font-semibold">{t`Public page sections`}</h3>
    <p className="text-sm text-muted">{t`What the space's public page shows about right now. A section also needs its own module to be on.`}</p>
    {query.isError ? <ErrorBlock error={query.error} onRetry={() => { void query.refetch(); }} /> : null}
    {query.isPending ? <LogoLoader label={t`Loading page settings…`} size={48} className="min-h-16 py-3" /> : null}
    {query.data ? <Form key={makerspaceId} makerspaceId={makerspaceId} initial={query.data} /> : null}
  </div>;
}
