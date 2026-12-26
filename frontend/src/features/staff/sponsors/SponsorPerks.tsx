import { formatDate, knownZone, localDateIn } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { fundraisingError, sponsorApi, sponsorKeys, type Perk } from "./staffSponsorsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { StaffListContext } from "../StaffListContext";

const day = (value: string) => formatDate(value.length === 10 ? `${value}T00:00:00` : value);

function PerkRow({ makerspaceId, perk, canRecord }: { makerspaceId: number; perk: Perk; canRecord: boolean }) {
  const client = useQueryClient();
  const tick = useMutation({
    mutationFn: (fulfilled: boolean) => sponsorApi.fulfil(makerspaceId, perk.id, fulfilled),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["staff-sponsor-perks", makerspaceId] }),
  });
  // A perk is late on the space's day, as the server's reminder is (space-clock-r6 F2).
  const today = localDateIn(knownZone(useContext(StaffListContext).makerspace?.timezone));
  const overdue = !perk.fulfilled_at && perk.due_on && perk.due_on < today;
  return <li className="flex min-h-11 flex-wrap items-center gap-3 border-b border-line py-2 text-sm last:border-0">
    <label className="flex min-h-11 flex-1 items-center gap-2">
      <input type="checkbox" checked={Boolean(perk.fulfilled_at)} disabled={!canRecord || tick.isPending}
        onChange={event => tick.mutate(event.target.checked)} />
      <span className={perk.fulfilled_at ? "text-muted line-through" : "text-ink"}>{perk.description}</span>
    </label>
    <span className={`text-xs ${overdue ? "text-danger" : "text-muted"}`}>
      {perk.fulfilled_at ? (perk.fulfilled_by_name ? t`Done ${ph({ day: day(perk.fulfilled_at) })} by ${ph({ fulfilledByName: perk.fulfilled_by_name })}` : t`Done ${ph({ day: day(perk.fulfilled_at) })}`)
        : perk.due_on ? (overdue ? t`Overdue since ${ph({ day: day(perk.due_on) })}` : t`Due ${ph({ day: day(perk.due_on) })}`) : t`No due date`}</span>
    {tick.error ? <span role="alert" className="text-xs text-danger">{fundraisingError(tick.error)}</span> : null}
  </li>;
}

/** A sponsor's perk checklist: copies of its tier's perks plus its own, each ticked off by staff. */
export function SponsorPerks({ makerspaceId, sponsorId, canRecord }: { makerspaceId: number; sponsorId: number; canRecord: boolean }) {
  const client = useQueryClient();
  const perks = useQuery({ queryKey: sponsorKeys.perks(makerspaceId, sponsorId), queryFn: () => sponsorApi.perks(makerspaceId, sponsorId) });
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  useUnsavedWork([description, due].some(Boolean));
  const add = useMutation({
    mutationFn: () => sponsorApi.createPerk(makerspaceId, { sponsor: sponsorId, description, due_on: due || null }),
    onSuccess: () => { setDescription(""); setDue(""); void client.invalidateQueries({ queryKey: ["staff-sponsor-perks", makerspaceId] }); },
  });
  return <section className="grid gap-3" aria-label={t`Perks`}>
    <h3 className="title-section">{t`Perks`}</h3>
    {perks.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading perks…`}</LiveStatus> : null}
    {perks.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(perks.error)}</p> : null}
    {perks.data?.length ? <ul>{perks.data.map(perk => <PerkRow key={perk.id} makerspaceId={makerspaceId} perk={perk}
      canRecord={canRecord} />)}</ul> : perks.data ? <p className="text-sm text-muted">{t`No perks yet.`}</p> : null}
    {canRecord ? <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); add.mutate(); }}>
      <label className="grid flex-1 gap-1 text-sm font-semibold text-ink">{t`New perk`}<input className="desk-input" required maxLength={300}
        value={description} onChange={event => setDescription(event.target.value)} /></label>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Due`}<input className="desk-input" type="date" value={due}
        onChange={event => setDue(event.target.value)} /></label>
      <button type="submit" className="desk-button" disabled={add.isPending}>{add.isPending ? t`Adding…` : t`Add`}</button>
    </form> : null}
    {add.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(add.error)}</p> : null}
  </section>;
}
