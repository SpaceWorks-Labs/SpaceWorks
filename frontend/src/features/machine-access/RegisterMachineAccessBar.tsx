import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { knownZone } from "../../lib/format";
import { StaffListContext } from "../staff/StaffListContext";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Modal } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { collectionResults, getMachines, getMachineTypes, machineKeys } from "../staff/machinesApi";
import { accessKeys, grantAccess } from "./api";
import { BoxArt } from "../../components/BoxSpinner";
import { DateBox } from "../../components/ui/DateBox";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { accessEndIso } from "./accessEnd";

/** Member register: give the selected members access to one machine or machine type (decision 319). */
export function RegisterMachineAccessBar({ makerspaceId, selected, onDone, onRemaining, memberName }: {
  makerspaceId: number; selected: number[]; onDone: () => void;
  onRemaining?: (membershipIds: number[]) => void; memberName?: (membershipId: number) => string | undefined;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState("");
  const [expires, setExpires] = useState("");
  // "Access ends" is a day of the space: access runs to its 23:59 there (space-clock-r3 F1).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [note, setNote] = useState("");
  const [remaining, setRemaining] = useState<number[] | null>(null);
  const machines = useQuery({ queryKey: machineKeys.list(makerspaceId), queryFn: () => getMachines(makerspaceId), enabled: open });
  const types = useQuery({ queryKey: machineKeys.types(makerspaceId), queryFn: () => getMachineTypes(makerspaceId), enabled: open });
  const save = useMutation({
    mutationFn: () => {
      const [kind, id] = target.split(":");
      return grantAccess(makerspaceId, { ...(remaining ? { member_ids: remaining } : { membership_ids: selected }), note, expires_at: expires ? accessEndIso(expires, spaceZone) : null,
        ...(kind === "machine" ? { machine_id: Number(id) } : { machine_type_id: Number(id) }) });
    },
    onSuccess: async (result) => {
      await client.invalidateQueries({ queryKey: accessKeys.all(makerspaceId) });
      if (!result.failed.length) {
        setOpen(false); setTarget(""); setRemaining(null); onDone();
      } else {
        setRemaining(result.failed.map(row => row.member_id));
        const membershipIds = result.failed.flatMap(row => row.membership_id == null ? [] : [row.membership_id]);
        onRemaining?.(membershipIds);
      }
    },
  });
  const missing = [machines, types].filter(query => !query.data && query.error && isRetryable(query.error));
  // The selection is gone after a full success, so this line is all that says it worked (persona-fx-workshop F3).
  if (!selected.length && !open) return save.data && !save.data.failed.length
    ? <LiveStatus className="text-sm text-success-ink">{plural(ph({ grantedCount: save.data.granted.length }), { one: "Access given to # member.", other: "Access given to # members." })}</LiveStatus> : null;
  return <>
    {selected.length > 0 ? <button type="button" className="desk-button w-fit" onClick={() => { save.reset(); setRemaining(null); setOpen(true); }}>{t`Give machine access to ${ph({ count: selected.length })} selected`}</button> : null}
    <Modal open={open} title={t`Give machine access`} onClose={() => setOpen(false)}>
      <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (target && !save.isPending) save.mutate(); }}>
        <label className="grid gap-1 text-sm">{t`Machine or machine type`}
          <select className="desk-input" required value={target} onChange={event => setTarget(event.target.value)}>
            <option value="">{t`Choose a machine or a type`}</option>
            <optgroup label={t`Every machine of a type`}>{collectionResults(types.data).map(row => <option key={row.id} value={`type:${row.id}`}>{row.name}</option>)}</optgroup>
            <optgroup label={t`One machine`}>{(machines.data?.results ?? []).map(row => <option key={row.id} value={`machine:${row.id}`}>{row.name}</option>)}</optgroup>
          </select></label>
        {missing.length ? <ErrorText resource={t`all machines and machine types`} onRetry={() => missing.forEach(query => { void query.refetch(); })} /> : null}
        <label className="grid gap-1 text-sm">{spaceZone ? t`Access ends (optional; through that day in ${ph({ spaceZone })})` : t`Access ends (optional)`}<DateBox className="desk-input" type="date" value={expires} onChange={event => setExpires(event.target.value)} /></label>
        <label className="grid gap-1 text-sm">{t`Note (optional)`}<input className="desk-input" maxLength={1000} value={note} onChange={event => setNote(event.target.value)} /></label>
        <button className="desk-button-primary w-fit" disabled={!target || save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Give access`}</button>
        {save.data?.failed.length ? <div role="alert" className="text-sm text-danger">
          <p>{plural(ph({ failedCount: save.data.failed.length }), { one: "# member could not be given access.", other: "# members could not be given access." })}</p>
          <ul>{save.data.failed.map(row => <li key={row.member_id}>
            {row.membership_id != null && memberName?.(row.membership_id) || t`Member #${ph({ memberId: row.member_id })}`} · {row.detail}
          </li>)}</ul>
        </div> : null}
        {save.error instanceof Error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
      </form>
    </Modal>
  </>;
}
