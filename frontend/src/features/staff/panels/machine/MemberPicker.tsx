import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ErrorText } from "../../../../components/ui/ErrorText";
import { SearchField } from "../../../../components/ui/SearchField";
import { staffRequest } from "../../../../lib/api";
import { isRetryable } from "../../../../lib/api/errors";
import { useDebouncedValue } from "../../../../lib/useDebouncedValue";

type MemberPage<T> = { count?: number; results: T[] };

/** One member search for the machine screens (screens-02b F11): it waits for a pause in typing and always says what it found. */
export function useMemberSearch<T>({ queryKey, fetchPage, enabled = true, minLetters = 0 }: {
  queryKey: readonly unknown[]; fetchPage: (search: string) => Promise<MemberPage<T>>; enabled?: boolean; minLetters?: number;
}) {
  const [search, setSearch] = useState("");
  const term = useDebouncedValue(search.trim());
  const query = useQuery({ queryKey: [...queryKey, term], queryFn: () => fetchPage(term), enabled: enabled && term.length >= minLetters });
  return { search, setSearch, term, query, rows: query.data?.results ?? [], more: Math.max(0, (query.data?.count ?? 0) - (query.data?.results.length ?? 0)) };
}

/** Loading, no match, more than fit, or a failure with a way to try again. Nothing when the list speaks for itself. */
export function MemberSearchNote({ found, className = "" }: { found: Pick<ReturnType<typeof useMemberSearch>, "query" | "rows" | "more" | "term">; className?: string }) {
  const { query, rows, more, term } = found;
  if (query.isError) return <div className={className}><ErrorText message={query.error instanceof Error ? query.error.message : t`Something went wrong.`}
    onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} /></div>;
  const note = query.isLoading ? t`Loading members…` : query.isSuccess && !rows.length ? (term ? t`No member matches ${ph({ search: term })}.` : t`No members to choose from.`)
    : more > 0 ? t`Refine your search to find more members.` : "";
  return note ? <p className={`text-sm text-muted ${className}`}>{note}</p> : null;
}

type Candidate = { user_id: number; display_name: string; username: string };

/** Pick a member for one machine: a search box and a select that never loses the chosen person when the results change. */
export function MemberSelect({ machineId, value, onChange, label, findLabel, emptyLabel, required = false }: {
  machineId: number; value: string; onChange: (value: string) => void; label: string; findLabel: string; emptyLabel: string; required?: boolean;
}) {
  const [names, setNames] = useState<Record<string, string>>({});
  const found = useMemberSearch<Candidate>({ queryKey: ["machines", machineId, "usage-members"], enabled: machineId > 0,
    fetchPage: search => staffRequest(`/admin/machines/${machineId}/usage-candidates?q=${encodeURIComponent(search)}`) });
  const nameOf = (row: Candidate) => row.display_name || row.username;
  const listed = found.rows.some(row => String(row.user_id) === value);
  return <>
    <label className="eyebrow grid gap-1">{findLabel}<SearchField className="desk-input" value={found.search} onChange={event => found.setSearch(event.target.value)} placeholder={t`Search by name`} disabled={!machineId} />
    </label>
    <label className="eyebrow grid gap-1">{label}
      <select className="desk-input" value={value} required={required} disabled={!machineId}
        onChange={event => { const row = found.rows.find(item => String(item.user_id) === event.target.value); if (row) setNames({ ...names, [event.target.value]: nameOf(row) }); onChange(event.target.value); }}>
        <option value="">{emptyLabel}</option>
        {value && !listed ? <option value={value}>{names[value] ?? t`Selected member #${ph({ member: value })}`}</option> : null}
        {found.rows.map(row => <option key={row.user_id} value={row.user_id}>{nameOf(row)}</option>)}
      </select>
    </label>
    {machineId ? <MemberSearchNote found={found} className="sm:col-span-2" /> : null}
  </>;
}
