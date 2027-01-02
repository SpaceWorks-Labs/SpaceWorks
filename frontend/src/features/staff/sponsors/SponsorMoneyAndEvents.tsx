import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { ConfirmDialog, ErrorBlock, SearchField } from "../../../components/ui";
import { formatMoney } from "../../../lib/money";
import { sendOnce } from "../eventProgramme/useOperationId";
import { eventKeys, type StaffEvent } from "../eventsApiTypes";
import { eventOptions } from "../eventTicketingApi";
import { SettlementDialog } from "../SettlementDialog";
import type { Settlement } from "../paymentsApi";
import { donationStaffApi, invalidateFundraising } from "./staffDonationsApi";
import { fundraisingError, sponsorApi, sponsorPaymentStatusLabel, sponsorKeys, type Charge, type ChargeInput } from "./staffSponsorsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { UnitLimitNote, useUnitLimited } from "../units/unitLimit";
import { useUnsavedForm } from "../../../lib/unsavedWork";

/** Hack-money G8: the body for "record as owed"; a prize-pool earmark always names its event. */
export function chargeBody(amount: string, description: string, eventId: string, prizePool: boolean): ChargeInput {
  const event_id = eventId ? Number(eventId) : null;
  return { amount, description, event_id, earmark: event_id && prizePool ? "prize_pool" : "general" };
}

type SponsorChargesProps = Parameters<typeof SponsorChargeList>[0];

/** Sponsor payments belong to the whole space: a role limited to one unit is told so instead (decision 2242). */
export function SponsorCharges(props: SponsorChargesProps) {
  if (useUnitLimited(props.makerspaceId)) return <section className="grid gap-3" aria-label={t`Sponsorship money`}>
    <h3 className="title-section">{t`Sponsorship money`}</h3><UnitLimitNote /></section>;
  return <SponsorChargeList {...props} />;
}

/** What the sponsor agreed to pay: each is an account-less charge, settled offline or by a pay link. */
function SponsorChargeList({ makerspaceId, sponsorId, canRecord, moneyOn = true }: {
  makerspaceId: number; sponsorId: number; canRecord: boolean;
  /** #184 G10: off, the server records no sponsor money (`charges_off`), so the form is not offered. */
  moneyOn?: boolean;
}) {
  const client = useQueryClient();
  const key = sponsorKeys.charges(makerspaceId, sponsorId);
  const charges = useQuery({ queryKey: key, queryFn: (): Promise<(Charge & { event_title?: string | null })[]> =>
    sponsorApi.charges(makerspaceId, sponsorId) });
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const [eventId, setEventId] = useState("");
  const searchId = useId();
  const [eventSearch, setEventSearch] = useState("");
  const [prizePool, setPrizePool] = useState(false);
  useUnsavedForm([amount, description, eventId, prizePool]);
  const [returning, setReturning] = useState<number | null>(null);
  const [settling, setSettling] = useState<number | null>(null);
  const refresh = (event?: number | null) => {
    void client.invalidateQueries({ queryKey: key });
    invalidateFundraising(client, makerspaceId);
    if (event) void client.invalidateQueries({ queryKey: ["hackathon-judging"] });
  };
  const received = useMutation({
    mutationFn: ({ payment, settlement }: { payment: number; settlement: Settlement }) =>
      donationStaffApi.markReceived(makerspaceId, payment, settlement),
    onSuccess: (_data, { payment }) => { setSettling(null); refresh(charges.data?.find(charge => charge.payment_id === payment)?.event); },
  });
  const events = useQuery({ queryKey: [...eventKeys.list(makerspaceId), "sponsor-options", sponsorId],
    enabled: (canRecord && moneyOn) || Boolean(charges.data?.some(charge => charge.event && !charge.event_title)),
    queryFn: async () => {
      type EventOption = Pick<StaffEvent, "id" | "title" | "starts_at">;
      return eventOptions<EventOption>(`/admin/makerspace/${makerspaceId}/sponsors/${sponsorId}/charges/event-options`);
    } });
  const now = Date.now();
  const titles = new Map((events.data ?? []).map(row => [row.id, row.title]));
  const search = eventSearch.trim().toLocaleLowerCase();
  const options = (events.data ?? []).filter(row => String(row.id) === eventId || row.title.toLocaleLowerCase().includes(search))
    .sort((a, b) => {
      const first = Date.parse(a.starts_at), second = Date.parse(b.starts_at);
      const pastA = first < now, pastB = second < now;
      if (pastA !== pastB) return pastA ? 1 : -1;
      return pastA ? second - first : first - second;
    });
  const raise = useMutation({
    mutationFn: () => {
      const body = chargeBody(amount, description, eventId, prizePool);
      return sendOnce(`sponsor-charge:${makerspaceId}:${sponsorId}`, body, key => sponsorApi.raiseCharge(makerspaceId, sponsorId, body, key)); // money-once
    },
    onError: () => refresh(), // a lost answer may have been saved
    onSuccess: charge => { setAmount(""); setDescription(""); setEventId(""); setPrizePool(false); refresh(charge.event ?? Number(eventId)); } });
  const back = useMutation({ mutationFn: (charge: number) => sponsorApi.returnCharge(makerspaceId, charge),
    onSuccess: (_data, id) => refresh(charges.data?.find(charge => charge.id === id)?.event) });
  return <section className="grid gap-3" aria-label={t`Sponsorship money`}>
    <h3 className="title-section">{t`Sponsorship money`}</h3>
    <p className="text-sm text-muted">{t`What the sponsor agreed to pay. Each amount is recorded as owed, then settled with a receipt.`}</p>
    {charges.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading sponsorship money…`}</LiveStatus> : null}
    {charges.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(charges.error)}</p> : null}
    {charges.data?.length ? <ul className="grid gap-2">{charges.data.map(charge => <li key={charge.id}
      className="flex flex-wrap items-center gap-3 text-sm">
      <span className="font-semibold tabular-nums text-ink">{formatMoney(charge.amount, charge.currency)}</span>
      <span className="text-muted">{charge.description}</span>
      {charge.event ? <span className="text-xs">{charge.earmark === "prize_pool"
        ? t`${ph({ eventTitle: charge.event_title || titles.get(charge.event) || t`Event #${ph({ event: charge.event })}` })} · prize pool`
        : charge.event_title || titles.get(charge.event) || t`Event #${ph({ event: charge.event })}`}</span> : null}
      <span className="ml-auto text-xs">{sponsorPaymentStatusLabel(charge.payment_status)}</span>
      {canRecord && charge.payment_status === "pending" && charge.payment_id ? <button type="button"
        className="desk-button" onClick={() => { received.reset(); setSettling(charge.payment_id); }}>
        {t`Record payment`}</button> : null}
      {canRecord && ["paid_online", "paid_offline"].includes(charge.payment_status) ? <button type="button"
        className="desk-button-ghost" disabled={back.isPending}
        onClick={() => setReturning(charge.id)}>{t`Return…`}</button> : null}
    </li>)}</ul> : charges.data ? <p className="text-sm text-muted">{t`Nothing recorded yet.`}</p> : null}
    {settling !== null ? <SettlementDialog count={1} pending={received.isPending}
      onCancel={() => setSettling(null)} error={received.error ? fundraisingError(received.error) : undefined}
      onConfirm={settlement => received.mutate({ payment: settling, settlement })} /> : null}
    <ConfirmDialog open={returning !== null} title={t`Open a refund case?`} confirmLabel={t`Open refund case`}
      message={t`This opens a refund case for the full payment. Nothing is paid back until someone with refund authority approves it under Refunds.`} onCancel={() => setReturning(null)}
      onConfirm={() => { if (returning !== null) back.mutate(returning); setReturning(null); }} />
    {canRecord && !moneyOn ? <p className="rounded-lg border border-line bg-panel p-3 text-sm text-muted">
      {t`This space is not recording donation or sponsor money right now, so no new amount can be added. A Space Manager turns on charges for donations under Features.`}</p> : null}
    {canRecord && moneyOn ? <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); raise.mutate(); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Amount`}<NumberTextInput money className="desk-input tabular-nums"
        required value={amount} onChange={text => setAmount(text)} /></label>
      <label className="grid flex-1 gap-1 text-sm font-semibold text-ink">{t`For`}<input className="desk-input" maxLength={200}
        value={description} onChange={event => setDescription(event.target.value)} /></label>
      <div className="grid gap-1 text-sm font-semibold text-ink">
        <label htmlFor={searchId}>{t`Search events`}</label>
        <SearchField id={searchId} value={eventSearch} onChange={event => setEventSearch(event.target.value)} />
      </div>
      {events.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(events.error)}</p> : null}
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Event (optional)`}<select className="desk-input" value={eventId} aria-busy={events.isFetching}
        onChange={event => { setEventId(event.target.value); if (!event.target.value) setPrizePool(false); }}>
        <option value="">{t`No particular event`}</option>
        {options.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}
      </select></label>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" disabled={!eventId} checked={prizePool}
        onChange={event => setPrizePool(event.target.checked)} />{t`Earmark for this event's prize pool`}</label>
      <button type="submit" className="desk-button" disabled={raise.isPending}>{raise.isPending ? t`Recording…` : t`Record as owed`}</button>
    </form> : null}
    {raise.error || back.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(raise.error || back.error)}</p> : null}
  </section>;
}

/** Events this sponsor backs: a link to the event's own sponsor row, never a copy of it. */
export function SponsorEventLinks({ makerspaceId, sponsorId, canRecord }: { makerspaceId: number; sponsorId: number; canRecord: boolean }) {
  const client = useQueryClient();
  const key = sponsorKeys.links(makerspaceId, sponsorId);
  const links = useQuery({ queryKey: key, queryFn: () => sponsorApi.links(makerspaceId, sponsorId) });
  const choices = useQuery({ queryKey: sponsorKeys.eventSponsors(makerspaceId), enabled: canRecord,
    queryFn: () => sponsorApi.eventSponsors(makerspaceId) });
  const open = (choices.data ?? []).filter(row => row.linked_sponsor_id === null && row.active);
  const [eventSponsor, setEventSponsor] = useState("");
  const link = useMutation({ mutationFn: () => sponsorApi.link(makerspaceId, sponsorId, Number(eventSponsor)),
    onSuccess: () => {
      setEventSponsor("");
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: sponsorKeys.eventSponsors(makerspaceId) });
    } });
  const unlink = useMutation({ mutationFn: (row: number) => sponsorApi.unlink(makerspaceId, row),
    onSuccess: () => void client.invalidateQueries({ queryKey: key }) });
  return <section className="grid gap-3" aria-label={t`Linked events`}>
    <h3 className="title-section">{t`Events`}</h3>
    {links.isLoading ? <LogoLoader label={t`Loading linked events…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={links.error || choices.error} resource={t`Linked events`} onRetry={() => { void links.refetch(); if (canRecord) void choices.refetch(); }} />
    {links.data?.length ? <ul className="grid gap-2">{links.data.map(row => <li key={row.id} className="flex items-center gap-3 text-sm">
      <span className="text-ink">{row.event_title}</span><span className="text-muted">{t`as “${ph({ label: row.label })}”`}</span>
      {canRecord ? <button type="button" className="desk-button-ghost ml-auto" disabled={unlink.isPending}
        onClick={() => unlink.mutate(row.id)}>{t`Unlink`}</button> : null}</li>)}</ul>
      : links.data ? <p className="text-sm text-muted">{t`Not linked to an event. Add the sponsor on the event first, then link it here.`}</p> : null}
    {canRecord && open.length ? <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); link.mutate(); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{t`Event sponsor`}<select className="desk-input" required
        value={eventSponsor} onChange={event => setEventSponsor(event.target.value)}>
        <option value="">{t`Choose an event sponsor`}</option>
        {open.map(row => <option key={row.id} value={row.id}>{t`${ph({ eventTitle: row.event_title })}: ${ph({ label: row.label })}`}</option>)}
      </select></label>
      <button type="submit" className="desk-button" disabled={link.isPending || !eventSponsor}>{link.isPending ? t`Linking…` : t`Link`}</button>
    </form> : null}
    {link.error || unlink.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(link.error || unlink.error)}</p> : null}
  </section>;
}
