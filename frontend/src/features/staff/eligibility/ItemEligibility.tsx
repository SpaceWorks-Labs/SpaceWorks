import { ph, t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { ConfirmDialog, ErrorBlock, ErrorText } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { eligibilityApi, eligibilityKeys, useEligibility, type EligibilityRule } from "./eligibilityApi";
import { AUDIENCE_LABELS, RuleEditor, isIncomplete, ruleFieldNames } from "./RuleEditor";

/**
 * "Who can use this" for ONE item (decision 977): a room, event, machine type, shop or inventory item. Shows the space
 * default as the fallback; saving writes an override for `itemKey` ("room:12"), clearing it falls back to the default.
 * Render it only for a Space Manager and only for a saved item (it needs the id). The server refuses everyone else (403).
 */
export function ItemEligibility({ makerspaceId, area, itemKey }: { makerspaceId: number; area: string; itemKey: string }) {
  const client = useQueryClient();
  const query = useEligibility(makerspaceId);
  const current = query.data?.areas?.find(row => row.area === area);
  const stored = current?.overrides?.find(row => row.item_key === itemKey);
  const override = stored?.rule ?? null;
  const itemName = stored?.item_name || itemKey;
  const [draft, setDraft] = useState<EligibilityRule | null | undefined>(undefined);
  const [confirming, setConfirming] = useState<string | null>(null);
  const saving = useRef(false);
  const itemScope = `${makerspaceId}/${area}/${itemKey}`;
  const rule = draft === undefined ? override : draft;
  const save = useMutation({ mutationFn: (next: EligibilityRule | null) => eligibilityApi.set(makerspaceId, area, next, itemKey),
    onSuccess: (_data, sent) => { setDraft(now => JSON.stringify(now) === JSON.stringify(sent) ? undefined : now); void client.invalidateQueries({ queryKey: eligibilityKeys.all(makerspaceId) }); },
    onSettled: () => { saving.current = false; setConfirming(null); },
  });
  // A refusal means this person does not manage these settings: show nothing. An outage is an error they can retry.
  const status = (query.error as { status?: number } | null)?.status;
  if (query.isError && !query.data && status !== 403 && status !== 404) return <ErrorBlock error={query.error} resource={t`who can use this`} onRetry={() => { void query.refetch(); }} />;
  if (!query.data || !current) return null;
  const fallback = current.default?.audience ?? current.legacy_audience;
  const canSave = !save.isPending && !isIncomplete(rule);
  const write = (next: EligibilityRule | null) => {
    if (saving.current || save.isPending) return;
    saving.current = true;
    save.mutate(next);
  };
  const submit = () => {
    if (!canSave) return;
    if (rule === null) setConfirming(itemScope);
    else write(rule);
  };
  const retry = () => {
    if (save.variables === null && rule === null) write(null);
    else submit();
  };
  const errors = placeFieldErrors(save.error, ruleFieldNames(rule));
  return <section aria-label={t`Who can use this`} className="grid gap-3 rounded-lg border border-line p-4">
    <h3 className="title-section">{t`Who can use this`}</h3>
    <RuleEditor rule={rule} onChange={setDraft} choices={query.data.choices} errorOn={errors.on}
      builtIn={AUDIENCE_LABELS[fallback]?.() ?? fallback} />
    <div><button type="button" className="desk-button-primary min-h-11" disabled={!canSave}
      onClick={submit}>{rule ? t`Save for this item` : t`Use the space default`}</button></div>
    {errors.general ? <ErrorText message={errors.general} onRetry={canSave && isRetryable(save.error) ? retry : undefined} /> : null}
    <ConfirmDialog open={confirming === itemScope} tone="danger" pending={save.isPending}
      title={t`Remove eligibility override?`} confirmLabel={t`Remove override`}
      message={t`This removes any eligibility override for ${ph({ itemKey: itemName })}. The item will use the space default. This cannot be undone.`}
      onCancel={() => setConfirming(null)} onConfirm={() => { if (confirming === itemScope) write(null); }} />
  </section>;
}
