import { t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../../components/ui/NumberTextInput";
import { machineRefusalText } from "../../machineRefusals";
import { UsageAttributionFields } from "./UsageAttributionFields";
import { ListRow, PagePager, RelativeTime } from "../../../../components/ui";
import { MachineTabContent } from "./MachineTabContent";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { addMachineUsage, collectionResults, getMachineUsage, machineKeys } from "../../machinesApi";
import { BoxArt } from "../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../lib/unsavedWork";
import { useStepBackPage } from "../../../../lib/useStepBackPage";

/** Where a usage row came from (`MachineUsageEntry.Source`). */
function sourceLabel(source: string) {
  switch (source) {
    case "manual": return t`Logged by hand`;
    case "typed_manual": return t`Logged from the service queue`;
    case "session": return t`Machine session`;
    default: return source.replace(/_/g, " ");
  }
}

export function UsageTab({ machineId, makerspaceId, canOperate }: {
  machineId: number;
  makerspaceId: number;
  canOperate: boolean;
}) {
  const queryClient = useQueryClient();
  const [hours, setHours] = useState("");
  const [note, setNote] = useState("");
  const [member, setMember] = useState("");
  const [startedAt, setStartedAt] = useState("");
  useUnsavedWork([hours, note, startedAt].some(Boolean));
  const [page, setPage] = useState(1);
  // The usage log is paged (24 a page, newest first, decision 2096); the page is part of the key.
  const usage = useQuery({
    queryKey: [...machineKeys.usage(machineId), page],
    queryFn: () => getMachineUsage(machineId, page),
    placeholderData: keepPreviousData,
  });
  const items = collectionResults(usage.data);
  useStepBackPage({ ...usage, data: { results: items } }, page, setPage);
  const pageInfo = usage.data && !Array.isArray(usage.data) ? usage.data : undefined;
  const add = useMutation({
    mutationFn: () => addMachineUsage(machineId, { hours, note: note.trim(), member: member ? Number(member) : undefined, started_at: startedAt ? new Date(startedAt).toISOString() : undefined }),
    onSuccess: async () => {
      setHours("");
      setNote("");
      setMember("");
      setStartedAt("");
      setPage(1);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: machineKeys.usage(machineId) }),
        queryClient.invalidateQueries({ queryKey: machineKeys.detail(machineId) }),
        queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) }),
      ]);
    },
  });

  return (
    <section>
      <h3 className="title-section mb-3">{t`Usage`}</h3>
      <MachineTabContent query={usage} resource={t`usage`} empty={!items.length} message={t`No usage logged yet. Add the first entry.`}>
      <div className="grid gap-2">
        {items.map((entry) => (
          <ListRow key={entry.id} title={`${entry.hours} h`} meta={<>{entry.note ? <span className="block break-words">{entry.note}</span> : null}{sourceLabel(entry.source)}{entry.logged_by_username ? ` · ${entry.logged_by_username}` : ""}</>}
            right={<RelativeTime date={entry.created_at} exact />} />
        ))}
      </div>
      <PagePager page={page} setPage={setPage} count={pageInfo?.count} next={pageInfo?.next} disabled={usage.isFetching} />
      </MachineTabContent>
      {canOperate ? (
        <form className="mt-3 grid gap-2 sm:grid-cols-[8rem_minmax(0,1fr)_auto] sm:items-end"
          onSubmit={(event) => { event.preventDefault(); add.mutate(); }}>
          <label className="eyebrow grid gap-1">{t`Hours`}<NumberTextInput decimals={2} className="desk-input" min="0.01" step="0.01" value={hours}
              onChange={text => setHours(text)} required />
          </label>
          <label className="eyebrow grid gap-1">{t`Note`}<input className="desk-input" maxLength={255} value={note}
              onChange={(event) => setNote(event.target.value)} />
          </label>
          <UsageAttributionFields machineId={machineId} member={member} startedAt={startedAt}
            onChange={value => { if (value.member !== undefined) setMember(value.member); if (value.started_at !== undefined) setStartedAt(value.started_at); }} />
          <button className="desk-button-primary" type="submit" disabled={add.isPending || !hours}>
            {add.isPending ? <><BoxArt size={16} mono />{t`Logging...`}</> : t`Add usage`}
          </button>
        </form>
      ) : null}
      {add.error instanceof Error ? <p className="mt-2 text-sm text-danger">{machineRefusalText(add.error)}</p> : null}
    </section>
  );
}
