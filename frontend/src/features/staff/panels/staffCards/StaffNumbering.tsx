// Staff-card numbering: its own prefix and pattern (apps/card_designs/staff_card_numbering.py), separate from
// member cards. Applies at once to the next card issued. An empty pattern restores STF-0001.
import { ph, t } from "@lingui/core/macro";

import { NumberPatternFields } from "../../../../components/card-designer/NumberPatternFields";
import { STAFF_TOKENS, patternProblem } from "../../../../components/card-designer/numberPattern";
import { Callout, ErrorBlock } from "../../../../components/ui";
import { useSaveStaffCardSettings, useStaffCardSettings } from "./api";
import { LogoLoader } from "../../../../components/LogoLoader";
import { BoxArt } from "../../../../components/BoxSpinner";
import { isRetryable } from "../../../../lib/api/errors";
import { UnsavedWork } from "../../../../lib/unsavedWork";
import { groupedChanges } from "../../../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../../../lib/useServerDraft";

/** One rule: the pattern writes the prefix into every number (screens-04-r4 F1). */
const NUMBER = [["prefix", "pattern"]] as const;

export function StaffNumbering({ makerspaceId }: { makerspaceId: number }) {
  const settings = useStaffCardSettings(makerspaceId);
  const save = useSaveStaffCardSettings(makerspaceId);
  const { value: draft, loaded, set: setDraft, saved: keepLater, changedElsewhere } = useServerDraft({ prefix: settings.data?.prefix ?? "", pattern: settings.data?.pattern ?? "" }, NUMBER);
  if (settings.isLoading) return <LogoLoader size={48} className="min-h-40 py-3" />;
  if (settings.isError || !settings.data) return <ErrorBlock error={settings.error} resource={t`staff card numbering`} onRetry={isRetryable(settings.error) ? () => void settings.refetch() : undefined} />;
  const saved = settings.data;
  const changed = draft.prefix !== loaded.prefix || draft.pattern !== loaded.pattern;
  const invalid = Boolean(patternProblem(draft.prefix, draft.pattern, STAFF_TOKENS));

  return <div className="grid max-w-2xl gap-4"><UnsavedWork dirty={changed} />
    <section className="grid gap-3 rounded-card border border-line bg-panel p-4" aria-label={t`Staff card numbering`}>
      <h3 className="text-sm font-semibold text-ink">{t`Staff card numbers`}</h3>
      <NumberPatternFields prefix={draft.prefix} pattern={draft.pattern} tokens={STAFF_TOKENS} onChange={setDraft} />
      <p className="text-xs text-muted">{t`Now issuing: ${ph({ preview: saved.preview.join(", ") })}. Cards already issued keep their number.`}</p>
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {save.error ? <ErrorBlock error={save.error} /> : null}
      <button type="button" className="desk-button-primary min-h-11 w-fit" disabled={!changed || invalid || save.isPending}
        onClick={() => save.mutate(() => groupedChanges(draft, loaded, NUMBER, async () => (await settings.refetch({ throwOnError: true })).data!), { onSuccess: () => keepLater(draft) })}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save numbering`}</button>
    </section>
    <Callout size="inline" tone={saved.auto_issue ? "success" : "warn"}
      lead={saved.auto_issue ? t`Cards are issued automatically when a staff role is granted.` : t`Cards are issued by hand. Switch on automatic issue under Features.`} />
  </div>;
}
