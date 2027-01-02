// Member-card numbering for one design target: the space default, or one title. The draft is saved at once
// but only reaches issued cards when the design is published (approved), so the panel says so while pending.
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { NumberScheme, NumberSchemeList } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import { Badge, ErrorBlock } from "../ui";
import { NumberPatternFields } from "./NumberPatternFields";
import { MEMBER_TOKENS, patternProblem } from "./numberPattern";
import { LogoLoader } from "../LogoLoader";
import { BoxArt } from "../BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { UnsavedWork } from "../../lib/unsavedWork";

const path = (makerspaceId: number) => `/admin/makerspaces/${makerspaceId}/card-number-schemes`;
const key = (makerspaceId: number) => ["card-number-schemes", makerspaceId] as const;

type Props = { makerspaceId: number; titleId: number | null; canEdit: boolean };

export function NumberingPanel(props: Props) {
  return <NumberingDraft key={`${props.makerspaceId}:${props.titleId}`} {...props} />;
}

function NumberingDraft({ makerspaceId, titleId, canEdit }: Props) {
  const client = useQueryClient();
  const schemes = useQuery({ queryKey: key(makerspaceId), queryFn: () => staffRequest<NumberSchemeList>(path(makerspaceId)) });
  const scheme = titleId === null ? schemes.data?.default : schemes.data?.titles.find((row) => row.title_id === titleId);
  const baseline = { prefix: scheme?.draft_prefix ?? "", pattern: scheme?.draft_pattern ?? "" };
  const [edited, setEdited] = useState<typeof baseline>();
  const draft = edited ?? baseline;
  const save = useMutation({
    mutationFn: (submitted: typeof baseline) => staffRequest<NumberScheme>(titleId === null ? path(makerspaceId) : `${path(makerspaceId)}/titles/${titleId}`,
      { method: "PUT", body: JSON.stringify(submitted) }),
    onSuccess: async (_, submitted) => {
      await client.invalidateQueries({ queryKey: key(makerspaceId) });
      setEdited(current => current === submitted ? undefined : current);
    },
  });
  if (schemes.isLoading) return <LogoLoader size={48} className="min-h-32 py-3" />;
  if (schemes.isError) return <ErrorBlock error={schemes.error} resource={t`card numbering`} onRetry={isRetryable(schemes.error) ? () => void schemes.refetch() : undefined} />;
  const changed = draft.prefix !== (scheme?.draft_prefix ?? "") || draft.pattern !== (scheme?.draft_pattern ?? "");
  const invalid = Boolean(patternProblem(draft.prefix, draft.pattern, MEMBER_TOKENS));

  return <section className="grid gap-3 rounded-card border border-line bg-panel p-4" aria-label={t`Card numbering`}><UnsavedWork dirty={canEdit && changed} />
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="text-sm font-semibold text-ink">{titleId === null ? t`Card numbering for this space` : t`Card numbering for this title`}</h3>
      {scheme?.pending ? <Badge tone="warn">{t`Draft: goes live when this design is published`}</Badge> : null}
    </div>
    <NumberPatternFields prefix={draft.prefix} pattern={draft.pattern} tokens={MEMBER_TOKENS} readOnly={!canEdit} onChange={(next) => setEdited(next.prefix === baseline.prefix && next.pattern === baseline.pattern ? undefined : next)} />
    {/* Only a pattern is live (numbering.scheme_for skips an empty one); the prefix fills its {PREFIX} token. */}
    {scheme && scheme.published_at && scheme.pattern ? <p className="text-xs text-muted">{t`Live now: ${ph({ pattern: scheme.pattern.replaceAll("{PREFIX}", scheme.prefix) })}`}</p> : null}
    {save.error ? <ErrorBlock error={save.error} /> : null}
    {canEdit ? <button type="button" className="desk-button-primary min-h-11 w-fit" disabled={!changed || invalid || save.isPending}
      onClick={() => save.mutate(draft)}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save draft`}</button> : null}
  </section>;
}
