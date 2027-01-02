import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useState } from "react";
import { ActionControl, Card } from "../../../components/ui";
import { ScreenHelp } from "../../help/HelpLink";
import { AsyncSearchPicker, type PickerOption } from "../AsyncSearchPicker";
import { panelField, panelInput } from "../eventPanelStyles";
import { useSpeakerCandidates } from "../eventSpeakersApi";
import { useEvent } from "../eventsApi";
import { eventErrorText } from "../eventUi";
import { useEventRoomChoices } from "../eventVenueApi";
import { useVenueFee, type VenueFee, type VenueFeeInput } from "./staffTicketingApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { formatMoney } from "../../../lib/money";
import { groupedChanges } from "../../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../../lib/useServerDraft";

const blank: VenueFeeInput = { payer_id: 0, mode: "inherit", basis: "flat", amount: null, room_id: null };

const bodyOf = (values: VenueFeeInput): VenueFeeInput => ({ ...values, amount: values.mode === "custom" ? values.amount ?? "0.00" : null });

/** One price: the amount means nothing without its mode and its unit (screens-04-r4 F1). */
const PRICE = [["mode", "basis", "amount"]] as const;
const valuesOf = (fee: VenueFee): VenueFeeInput => ({ payer_id: fee.payer, mode: fee.mode, basis: fee.basis, amount: fee.amount,
  room_id: fee.room, organization_id: fee.organization });

const relationLabel = (relation: string) => relation === "member" ? t`Member` : relation === "staff" ? t`Event staff` : t`Registered for this event`;

/** #128 C-20: what an outside organiser pays to host this event. Charged once, when the event is published.
 * Open items B9: the payer and the room are picked by name, never typed as raw ids. */
export function EventVenueFeeForm({ eventId, disabled = false }: { eventId: number; disabled?: boolean }) {
  const event = useEvent(eventId);
  const makerspaceId = event.data?.makerspace_id ?? 0;
  const { fee, save, charge } = useVenueFee(eventId, makerspaceId);
  const rooms = useEventRoomChoices(makerspaceId, Boolean(makerspaceId));
  const { value: values, loaded, set: setValues, saved: savedValues, changedElsewhere } = useServerDraft<VenueFeeInput>(fee.data ? valuesOf(fee.data) : blank, PRICE);
  const { value: payer, set: setPayer, saved: savedPayer } = useServerDraft<PickerOption | null>(fee.data ? { id: fee.data.payer, label: fee.data.payer_name } : null);
  const [term, setTerm] = useState("");
  const candidates = useSpeakerCandidates(eventId, term);
  const set = <K extends keyof VenueFeeInput>(key: K, value: VenueFeeInput[K]) => setValues(current => ({ ...current, [key]: value }));
  const charged = Boolean(fee.data && fee.data.status !== "configured");
  const locked = disabled || charged;
  const error = save.error || charge.error;
  const total = fee.data ? formatMoney(fee.data.quote_total, fee.data.currency) : "";
  const options: PickerOption[] = (candidates.data?.results ?? []).map(row => ({ id: row.id, label: row.display_name || row.username,
    detail: relationLabel(row.relation) }));
  const roomRows = rooms.data?.results ?? [];
  // A room set before (or no longer offered) stays selectable so saving never drops it silently.
  const knownRoom = values.room_id && !roomRows.some(room => room.id === values.room_id) ? values.room_id : null;
  return <Card><form className="grid gap-4" aria-label={t`Venue fee`} onSubmit={submit => { submit.preventDefault();
    if (!values.payer_id) return;
    save.mutate(fee.data ? () => groupedChanges(bodyOf(values), bodyOf(loaded), PRICE,
      async () => bodyOf(valuesOf((await fee.refetch({ throwOnError: true })).data!))) : bodyOf(values), { onSuccess: () => { savedValues(values); savedPayer(payer); } }); }}>
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="title-section">{t`Venue fee for hosting`}</h3>
      <ScreenHelp screen="events.venue-fees" className="" /></div>
    {fee.isLoading ? <LogoLoader label={t`Loading the venue fee…`} size={48} className="min-h-16 py-3" /> : null}
    {fee.data?.last_charge_error ? <LiveStatus className="text-sm text-danger">{
      fee.data.last_charge_error === "venue_room_already_booked" ? t`The venue fee could not be charged because the room is already booked. Review the room before charging again.`
        : fee.data.charge_retry_blocked ? t`The venue fee could not be charged. Review the fee before charging again.`
        : t`The venue fee could not be charged. The system will retry.`}</LiveStatus>
    : fee.data ? <p className="text-sm text-muted">{fee.data.status === "charged" ? t`${ph({ payerName: fee.data.payer_name })} pays ${ph({ quoteTotal: total })} · charged.`
      : fee.data.status === "free" ? t`${ph({ payerName: fee.data.payer_name })} pays ${ph({ quoteTotal: total })} · nothing to charge.`
      : t`${ph({ payerName: fee.data.payer_name })} pays ${ph({ quoteTotal: total })} · charged when the event is published.`}</p> : null}
    <AsyncSearchPicker label={t`Who pays`} helper={t`Search this space's members, event staff and people registered for this event. Type at least two characters.`}
      placeholder={t`Search by name or username`} selected={payer ? [payer] : []} options={options}
      loading={term.length >= 2 && candidates.isFetching} error={candidates.error ? eventErrorText(candidates.error) : null}
      emptyText={term.length >= 2 ? t`No matching accounts.` : t`Type at least two characters.`} disabled={locked}
      onSearch={setTerm} onChange={next => { const picked = next[next.length - 1] ?? null; setPayer(picked); set("payer_id", picked?.id ?? 0); }} />
    <label className={panelField}>{t`Room (optional, its venue price applies)`}<select className={panelInput} value={values.room_id ?? ""} disabled={locked || rooms.isLoading}
        onChange={change => set("room_id", change.target.value ? Number(change.target.value) : null)}>
      <option value="">{t`No room`}</option>
      {roomRows.map(room => <option key={room.id} value={room.id}>{room.capacity ? t`${ph({ roomName: room.name })} (fits ${ph({ capacity: room.capacity })})` : room.name}</option>)}
      {knownRoom ? <option value={knownRoom}>{t`The room set before`}</option> : null}
    </select></label>
    {rooms.isError ? <p className="text-sm text-muted">{t`Rooms can't be listed here (Bookings may be off). The fee can still use the space price.`}</p> : null}
    <p className="text-sm text-muted">{t`If a room booking already covers this event, link that booking to the event instead. A fee for the same room and time is refused so the room is not charged twice.`}</p>
    <label className={panelField}>{t`Price`}<select className={panelInput} value={values.mode} disabled={locked}
      onChange={change => set("mode", change.target.value as VenueFeeInput["mode"])}>
      <option value="inherit">{t`Room or space price`}</option><option value="free">{t`Free`}</option><option value="custom">{t`Custom`}</option></select></label>
    {values.mode === "custom" ? <>
      <label className={panelField}>{fee.data ? t`Amount (${ph({ currency: fee.data.currency })})` : t`Amount`}<NumberTextInput money required currency={fee.data?.currency} className={panelInput} min="0" step="0.01" value={values.amount ?? ""}
        disabled={locked} onChange={text => set("amount", text)} /></label>
      <label className={panelField}>{t`Charged`}<select className={panelInput} value={values.basis} disabled={locked}
        onChange={change => set("basis", change.target.value as VenueFeeInput["basis"])}>
        <option value="flat">{t`Once`}</option><option value="per_hour">{t`Per hour of the event`}</option></select></label>
    </> : null}
    <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
    {error ? <p role="alert" className="text-sm text-danger">{eventErrorText(error)}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button className="desk-button-primary" type="submit" disabled={locked || save.isPending || !values.payer_id}>{t`Save venue fee`}</button>
      {fee.data?.status === "configured" ? <ActionControl action={{ label: t`Charge now`, disabled: disabled || charge.isPending, onClick: () => charge.mutate(),
        confirm: { title: t`Charge the venue fee now?`, message: t`${ph({ payerName: fee.data.payer_name })} owes ${ph({ quoteTotal: total })} at once, and the fee can no longer be changed here.`, confirmLabel: t`Charge the fee` } }} /> : null}
    </div>
  </form></Card>;
}
