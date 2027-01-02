import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { knownZone } from "../../lib/format";
import { StaffListContext } from "../staff/StaffListContext";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { accessKeys, findCandidates, grantAccess, type Candidate } from "./api";
import { BoxArt } from "../../components/BoxSpinner";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { DateBox } from "../../components/ui/DateBox";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { SearchField } from "../../components/ui/SearchField";
import { accessEndIso } from "./accessEnd";
import { useUnsavedWork } from "../../lib/unsavedWork";

export type AccessTarget = { machines: { id: number; name: string; machine_type: number }[]; types: { id: number; name: string }[] };

/** Give one or many members access to one machine or one machine type; optional expiry and note. */
export function MachineAccessGrantForm({ makerspaceId, targets, fixed, preselected = [], onDone }: {
  makerspaceId: number; targets: AccessTarget;
  /** Lock the target (a type page or a machine drawer): `type:ID` or `machine:ID`. */
  fixed?: string; preselected?: Candidate[]; onDone?: () => void;
}) {
  const client = useQueryClient();
  const [target, setTarget] = useState("");
  const effectiveTarget = fixed ?? target;
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<Candidate[]>(preselected);
  const [expires, setExpires] = useState("");
  // "Access ends" is a day of the space: access runs to its 23:59 there (space-clock-r3 F1).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [note, setNote] = useState("");
  // Who the last save was for: the chosen list shrinks to the people who failed.
  const [names, setNames] = useState(new Map<number, string>());
  useUnsavedWork([expires, note].some(Boolean));
  const candidates = useQuery({ queryKey: accessKeys.candidates(makerspaceId, search), queryFn: () => findCandidates(makerspaceId, search), enabled: search.trim().length > 0 });
  const save = useMutation({
    mutationFn: () => {
      const [kind, id] = effectiveTarget.split(":");
      return grantAccess(makerspaceId, { member_ids: chosen.map(row => row.user_id), expires_at: expires ? accessEndIso(expires, spaceZone) : null, note,
        ...(kind === "machine" ? { machine_id: Number(id) } : { machine_type_id: Number(id) }) });
    },
    onSuccess: async (result) => {
      await client.invalidateQueries({ queryKey: accessKeys.all(makerspaceId) });
      setNames(new Map(chosen.map(row => [row.user_id, row.name])));
      const failed = new Set(result.failed.map(row => row.member_id));
      setChosen(chosen.filter(row => failed.has(row.user_id)));
      if (!failed.size) { setNote(""); setExpires(""); onDone?.(); }
    },
  });
  const add = (row: Candidate) => { if (!chosen.some(item => item.user_id === row.user_id)) setChosen([...chosen, row]); setSearch(""); };
  return <form className="grid gap-3 rounded-xl border border-line bg-panel p-3" aria-label={t`Give machine access`}
    onSubmit={event => { event.preventDefault(); save.mutate(); }}>
    <h3 className="title-panel">{t`Give machine access`}</h3>
    {fixed ? null : <label className="grid gap-1 text-sm">{t`Machine or machine type`}
      <select className="desk-input" required value={target} onChange={event => setTarget(event.target.value)}>
        <option value="">{t`Choose a machine or a type`}</option>
        <optgroup label={t`Every machine of a type`}>{targets.types.map(row => <option key={`t${row.id}`} value={`type:${row.id}`}>{row.name}</option>)}</optgroup>
        <optgroup label={t`One machine`}>{targets.machines.map(row => <option key={`m${row.id}`} value={`machine:${row.id}`}>{row.name}</option>)}</optgroup>
      </select></label>}
    <label className="grid gap-1 text-sm">{t`Find members`}
      <SearchField className="desk-input" value={search} onChange={event => setSearch(event.target.value)} placeholder={t`Search by name`}
        // Enter here searches; it must never give the people already chosen their access.
        onKeyDown={event => { if (event.key === "Enter") event.preventDefault(); }} /></label>
    <QueryErrors queries={[candidates]} />
    {search.trim() && candidates.data?.results.length === 0 ? <p className="text-sm text-muted">{t`No members match "${ph({ search: search.trim() })}".`}</p> : null}
    {search.trim() && candidates.data?.results.length ? <ul className="flex flex-wrap gap-2" aria-label={t`Matching members`}>{candidates.data.results.map(row =>
      <li key={row.user_id}><button type="button" className="desk-button-ghost min-h-11" onClick={() => add(row)}>{t`Add ${ph({ name: row.name })}`}</button></li>)}</ul> : null}
    {chosen.length ? <ul className="flex flex-wrap gap-2" aria-label={t`Members to give access`}>{chosen.map(row =>
      <li key={row.user_id} className="flex items-center gap-1 rounded-full border border-line px-3 py-1 text-sm">{row.name}
        <button type="button" className="min-h-11 px-1 text-muted" aria-label={t`Remove ${ph({ name: row.name })}`} onClick={() => setChosen(chosen.filter(item => item.user_id !== row.user_id))}>×</button></li>)}</ul> : null}
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">{spaceZone ? t`Access ends (optional; through that day in ${ph({ spaceZone })})` : t`Access ends (optional)`}<DateBox className="desk-input" type="date" value={expires} onChange={event => setExpires(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Note (optional)`}<input className="desk-input" maxLength={1000} value={note} onChange={event => setNote(event.target.value)} /></label>
    </div>
    <button className="desk-button-primary w-fit" disabled={!effectiveTarget || !chosen.length || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Give access`}</button>
    {save.data?.granted.length ? <LiveStatus className="text-sm text-success-ink">{plural(ph({ grantedCount: save.data.granted.length }), { one: "Access given to # member.", other: "Access given to # members." })}</LiveStatus> : null}
    {save.data?.failed.length ? <div role="alert" className="text-sm text-danger">
      <p>{plural(ph({ failedCount: save.data.failed.length }), { one: "# member could not be given access.", other: "# members could not be given access." })}</p>
      <ul>{save.data.failed.map(row => <li key={row.member_id}>{names.get(row.member_id) ?? t`Member #${ph({ memberId: row.member_id })}`} · {row.detail}</li>)}</ul>
    </div> : null}
    {save.error instanceof Error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
  </form>;
}
