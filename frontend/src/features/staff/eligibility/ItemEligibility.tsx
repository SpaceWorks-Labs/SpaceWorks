import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ErrorText } from "../../../components/ui";
import { eligibilityApi, eligibilityKeys, useEligibility, type EligibilityRule } from "./eligibilityApi";
import { AUDIENCE_LABELS, RuleEditor, isIncomplete } from "./RuleEditor";

/**
 * "Who can use this" for ONE item (decision 977): a room, event, machine type, shop or inventory item. Shows the space
 * default as the fallback; saving writes an override for `itemKey` ("room:12"), clearing it falls back to the default.
 * Render it only for a Space Manager and only for a saved item (it needs the id). The server refuses everyone else (403).
 */
export function ItemEligibility({ makerspaceId, area, itemKey }: { makerspaceId: number; area: string; itemKey: string }) {
  const client = useQueryClient();
  const query = useEligibility(makerspaceId);
  const current = query.data?.areas?.find(row => row.area === area);
  const override = current?.overrides?.find(row => row.item_key === itemKey)?.rule ?? null;
  const [draft, setDraft] = useState<EligibilityRule | null | undefined>(undefined);
  const rule = draft === undefined ? override : draft;
  const save = useMutation({ mutationFn: (next: EligibilityRule | null) => eligibilityApi.set(makerspaceId, area, next, itemKey),
    onSuccess: () => { setDraft(undefined); void client.invalidateQueries({ queryKey: eligibilityKeys.all(makerspaceId) }); } });
  if (!query.data || !current) return null;
  const fallback = current.default?.audience ?? current.legacy_audience;
  return <section aria-label={t`Who can use this`} className="grid gap-3 rounded-lg border border-line p-4">
    <h3 className="title-section">{t`Who can use this`}</h3>
    <RuleEditor rule={rule} onChange={setDraft} choices={query.data.choices}
      builtIn={AUDIENCE_LABELS[fallback]?.() ?? fallback} />
    <div><button type="button" className="desk-button-primary min-h-11" disabled={save.isPending || isIncomplete(rule)}
      onClick={() => save.mutate(rule)}>{rule ? t`Save for this item` : t`Use the space default`}</button></div>
    {save.error ? <ErrorText message={save.error instanceof Error ? save.error.message : ""} /> : null}
  </section>;
}
