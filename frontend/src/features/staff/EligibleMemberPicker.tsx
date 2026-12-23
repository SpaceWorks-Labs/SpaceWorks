import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock } from "../../components/ui";
import { AsyncSearchPicker } from "./AsyncSearchPicker";
import { useBookingEligibleMembers } from "./staffBookingApi";

/** Picks the member a room or machine is booked for, by server search; the chosen member stays named (screens-01a F11). */
export function EligibleMemberPicker({ spaceId, label, memberId, onChange }: {
  spaceId: number; label: string; memberId: number; onChange: (memberId: number) => void;
}) {
  const [term, setTerm] = useState("");
  const [name, setName] = useState("");
  const members = useBookingEligibleMembers(spaceId, term);
  const found = members.data?.results ?? [];
  return <>
    <AsyncSearchPicker label={label} placeholder={t`Type a name, email or member number`}
      helper={(members.data?.count ?? 0) > found.length ? t`Showing the first ${ph({ rowsCount: found.length })}. Type to narrow the list.` : undefined}
      selected={memberId ? [{ id: memberId, label: name || t`Member #${ph({ id: memberId })}` }] : []}
      options={found.map(row => ({ id: row.member_id, label: row.display_name }))}
      loading={members.isLoading} emptyText={members.error ? t`The members could not be loaded.` : t`No active member matches.`} onSearch={setTerm}
      onChange={next => { const row = next.at(-1); setName(row?.label ?? ""); onChange(row?.id ?? 0); }} />
    {members.error ? <ErrorBlock error={members.error} resource={t`the members`} onRetry={() => { void members.refetch(); }} /> : null}
  </>;
}
