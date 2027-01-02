import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../components/BoxSpinner";
import { ErrorText } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { groupingErrorText, groupingKeys, groupingsApi, useGroupingDimensions, type GroupingDimension } from "./groupingsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { UnsavedWork } from "../../../lib/unsavedWork";

/** Off switch, no `manage_member_units`, or a row outside the caller reach: the server says 404/403. */
const hidden = (error: unknown) => error instanceof StructuredApiError && [403, 404].includes(error.status);

/** Per dimension, the chosen value names (a dimension with none chosen is not limited). */
export function scopeGroups(dimensions: GroupingDimension[], valueIds: number[]) {
  return dimensions.map(dimension => ({ dimension: dimension.name,
    values: dimension.values.filter(value => valueIds.includes(value.id)).map(value => value.name) }))
    .filter(group => group.values.length > 0);
}

/** The plain-words summary shown before saving: what this person will see. */
export function scopeSummary(groups: { dimension: string; values: string[] }[], name: string): string {
  if (!groups.length) return t`${name} sees every member of the space (as far as their role allows).`;
  const parts = groups.map(group => t`${ph({ dimension: group.dimension })} is ${ph({ values: group.values.join(t` or `) })}`).join(t` and `);
  return t`${name} sees only members whose ${parts}. A member with no value in those dimensions is hidden. A unit limit, if set, narrows this further.`;
}

/**
 * Confine one staff member to members holding chosen grouping values (`membership.grouping_scoped_staff`),
 * ANDed with any unit limit: values of the same dimension are alternatives, different dimensions must all match.
 * Organization access and the platform administrator are never limited. Rendered only when the server answers.
 */
export function StaffGroupingScopeField({ makerspaceId, membershipId, name }: { makerspaceId: number; membershipId: number; name: string }) {
  const client = useQueryClient();
  const key = groupingKeys.staffScope(makerspaceId, membershipId);
  const scope = useQuery({ queryKey: key, queryFn: () => groupingsApi.staffScope(makerspaceId, membershipId), retry: false });
  const dimensions = useGroupingDimensions(makerspaceId, scope.isSuccess);
  const [choice, setChoice] = useState<number[] | undefined>(undefined);
  const save = useMutation({
    mutationFn: (ids: number[]) => groupingsApi.setStaffScope(makerspaceId, membershipId, ids),
    onSuccess: data => { client.setQueryData(key, data); setChoice(undefined); void client.invalidateQueries({ queryKey: ["members", makerspaceId] }); void client.invalidateQueries({ queryKey: ["modules", makerspaceId] }); },
  });
  if (scope.isPending || hidden(scope.error)) return null;
  const saved = scope.data?.value_ids ?? [];
  const value = choice ?? saved;
  const live = (dimensions.data?.dimensions ?? []).filter(dimension => !dimension.archived && dimension.values.some(item => !item.archived));
  const toggle = (id: number, on: boolean) => { save.reset(); setChoice(on ? [...value, id] : value.filter(item => item !== id)); };
  const dirty = choice !== undefined && [...choice].sort().join() !== [...saved].sort().join();
  return <section aria-labelledby={`grouping-scope-${membershipId}`} className="grid gap-3 border-t border-line pt-4"><UnsavedWork dirty={dirty} />
    <div className="grid gap-1">
      <h3 id={`grouping-scope-${membershipId}`} className="title-section">{t`Grouping limit`}</h3>
      <p className="text-sm text-muted">{t`Limit ${name} to members holding chosen grouping values, on top of any unit limit. Organization access is never limited.`}</p>
    </div>
    {scope.isError ? <ErrorText message={groupingErrorText(scope.error)} onRetry={isRetryable(scope.error) ? () => void scope.refetch() : undefined} /> : <>
      {live.length ? live.map(dimension => <fieldset key={dimension.id} className="grid gap-1">
        <legend className="text-sm font-semibold text-ink">{dimension.name}</legend>
        {dimension.values.filter(item => !item.archived || value.includes(item.id)).map(item =>
          <label key={item.id} className="flex min-h-11 items-center gap-2 text-sm"
            style={{ paddingInlineStart: `${(item.path.split("/").length - 3) * 1.25}rem` }}>
            <input type="checkbox" className="h-5 w-5 accent-accent" checked={value.includes(item.id)} disabled={save.isPending}
              onChange={event => toggle(item.id, event.target.checked)} />{item.name}</label>)}
      </fieldset>) : dimensions.isError ? <ErrorText message={groupingErrorText(dimensions.error)} resource={isRetryable(dimensions.error) ? t`the grouping values` : undefined}
        onRetry={isRetryable(dimensions.error) ? () => void dimensions.refetch() : undefined} />
        : dimensions.isSuccess ? <p className="text-sm text-muted">{t`Add grouping values first to limit staff by them.`}</p> : null}
      {/* Without the values the summary would claim that no limit applies. */}
      {dimensions.data ? <LiveStatus className="text-sm text-ink">{scopeSummary(scopeGroups(dimensions.data.dimensions, value), name)}</LiveStatus> : null}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="desk-button min-h-11" disabled={save.isPending || !dirty} onClick={() => save.mutate(value)}>
          {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save grouping limit`}</button>
        {save.isSuccess ? <LiveStatus as="span" className="text-sm text-muted">{t`Grouping limit saved.`}</LiveStatus> : null}
      </div>
      {save.error ? <ErrorText message={groupingErrorText(save.error)} /> : null}
    </>}
  </section>;
}
