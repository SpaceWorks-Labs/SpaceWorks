import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../components/BoxSpinner";
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorText } from "../../../components/ui";
import { isSurfaceOff, StructuredApiError } from "../../../lib/api";
import { groupingErrorText, groupingKeys, groupingsApi, useGroupingDimensions } from "./groupingsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { UnsavedWork } from "../../../lib/unsavedWork";

const INDENT = " ";

/**
 * The grouping values of one member (`PUT memberships/<mid>/groupings`), one select per dimension. A scoped staff member is
 * only offered values inside their own scope (the server also refuses others). Hidden while `membership.groupings` is off.
 */
export function MemberGroupingsField({ makerspaceId, membershipId }: { makerspaceId: number; membershipId: number }) {
  const client = useQueryClient();
  const key = groupingKeys.member(makerspaceId, membershipId);
  const current = useQuery({ queryKey: key, queryFn: () => groupingsApi.memberGroupings(makerspaceId, membershipId), retry: false });
  const dimensions = useGroupingDimensions(makerspaceId, current.isSuccess);
  const [draft, setDraft] = useState<Record<string, number | null>>({});
  const save = useMutation({
    mutationFn: () => groupingsApi.setMemberGroupings(makerspaceId, membershipId, draft),
    onSuccess: data => {
      client.setQueryData(key, data); setDraft({});
      void client.invalidateQueries({ queryKey: ["membership-l4", makerspaceId, "register"] });
      void client.invalidateQueries({ queryKey: ["members", makerspaceId] });
    },
  });
  if (isSurfaceOff(current.error) || (current.error instanceof StructuredApiError && [403, 404].includes(current.error.status))) return null;
  if (current.isPending) return <LogoLoader label={t`Loading groupings…`} size={48} className="min-h-16 py-3" />;
  if (current.isError) return <ErrorText message={groupingErrorText(current.error)} />;
  const live = (dimensions.data?.dimensions ?? []).filter(dimension => !dimension.archived);
  if (!live.length) return null;
  const shown = (dimensionId: number) => {
    const edited = draft[String(dimensionId)];
    return edited !== undefined ? edited : current.data.values[String(dimensionId)]?.id ?? null;
  };
  const dirty = Object.keys(draft).length > 0;
  return <div className="grid gap-3"><UnsavedWork dirty={dirty} />
    {live.map(dimension => {
      const assigned = current.data.values[String(dimension.id)];
      const options = dimension.values.filter(value => !value.archived || value.id === assigned?.id);
      if (assigned && !options.some(value => value.id === assigned.id)) options.push(assigned);
      return <label key={dimension.id} className="grid gap-1 text-sm font-semibold text-ink">{dimension.name}
        <select className="desk-input max-w-full font-normal" value={shown(dimension.id) ?? ""} disabled={save.isPending}
          onChange={event => { save.reset(); setDraft(prev => ({ ...prev, [String(dimension.id)]: event.target.value ? Number(event.target.value) : null })); }}>
          <option value="">{t`Not set`}</option>
          {options.map(value => <option key={value.id} value={value.id} disabled={value.archived}>{INDENT.repeat(Math.max(0, value.path.split("/").length - 3))}{value.name}</option>)}
        </select></label>;
    })}
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className="desk-button min-h-11" disabled={save.isPending || !dirty} onClick={() => save.mutate()}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save groupings`}</button>
      {save.isSuccess ? <LiveStatus as="span" className="text-sm text-muted">{t`Groupings saved.`}</LiveStatus> : null}
    </div>
    {save.error ? <ErrorText message={groupingErrorText(save.error)} /> : null}
  </div>;
}
