import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { LogoLoader } from "../../components/LogoLoader";
import { ActionControl, ErrorBlock, ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { anthiasKeys, NOW_SECTIONS, nowConfigApi, type NowConfig, type NowSection } from "./anthiasApi";
import type { DisplayPrivacy } from "./api";
import { privacyLabel } from "./DisplayConfigFields";
import { PanelOrderEditor } from "./PanelOrderEditor";
import { LiveStatus } from "../../components/ui/LiveStatus";

export const nowSectionLabel = (key: NowSection): string => ({ here_now: t`Here now`, machines: t`Machines now`, events: t`Events calendar`,
  public_stats: t`Public stats`, opening_hours: t`Opening hours` })[key];

function Form({ makerspaceId, initial }: { makerspaceId: number; initial: NowConfig }) {
  const client = useQueryClient();
  const [sections, setSections] = useState(initial.sections);
  const [privacy, setPrivacy] = useState<DisplayPrivacy>(initial.privacy);
  const [refresh, setRefresh] = useState(String(initial.refresh_seconds));
  const save = useMutation({ mutationFn: () => nowConfigApi.put(makerspaceId, { sections, privacy, refresh_seconds: Number(refresh) }),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: anthiasKeys.nowConfig(makerspaceId) }),
      client.invalidateQueries({ queryKey: ["space-now"], predicate: query => query.queryKey[2] === "config" })]) });
  const errors = placeFieldErrors(save.error, ["privacy", "refresh_seconds"]);
  const noSections = sections.length === 0;
  // P4-F12: an empty or out-of-range refresh is caught here, never sent as Number("") = 0.
  const refreshProblem = parseIntegerDraft(refresh, 10, 600).error ?? undefined;
  return <div className="grid gap-3 sm:grid-cols-2">
    <PanelOrderEditor legend={t`Sections, in order`} all={NOW_SECTIONS} value={sections} label={nowSectionLabel} onChange={setSections} />
    <div className="grid content-start gap-3">
      <Field label={t`Who Here now shows`} error={errors.on("privacy")} hint={t`Never shows more than a visitor could see before.`}>
        <select className="desk-input" value={privacy} onChange={(e) => setPrivacy(e.target.value as DisplayPrivacy)}>
          {(["profiles", "first_names", "counts"] as const).map((p) => <option key={p} value={p}>{privacyLabel(p)}</option>)}</select></Field>
      <Field label={t`Refresh every (seconds)`} error={errors.on("refresh_seconds") ?? refreshProblem} hint={t`Between 10 and 600.`}>
        <input className="desk-input" inputMode="numeric" value={refresh} onChange={(e) => setRefresh(e.target.value.replace(/\D/g, ""))} /></Field>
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
    {query.data ? <Form key={JSON.stringify(query.data)} makerspaceId={makerspaceId} initial={query.data} /> : null}
  </div>;
}
