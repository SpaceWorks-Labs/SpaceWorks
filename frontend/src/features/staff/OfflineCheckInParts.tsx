import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useRef, type RefObject } from "react";

import { formatLocale } from "../../lib/format";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { offlineSyncOutcomeLabel } from "./checkInLabels";
import { findGuest } from "./eventCheckInOfflineRecords";
import { isSendOnly, unsentCount, type OfflineCheckInState } from "./eventCheckInOfflineStore";

/** What is left once the attendee list is gone: never removed without a word (decision 2271). */
export function UnsentWork({ state, tooLate, switchedOff }: { state: OfflineCheckInState; tooLate: boolean; switchedOff: boolean }) {
  const deadline = new Date(state.roster.sync_deadline).toLocaleString(formatLocale());
  if (!unsentCount(state)) return switchedOff || state.lost?.length ? null : <p className="text-muted">{t`Everything on this device was sent. Download the roster to scan again.`}</p>;
  const names = (item: { checkin_token: string }) => findGuest(state.roster.registrations, item)?.name ?? "";
  const named = state.operations.some(item => names(item));
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-2 text-warn-ink">
    <p className="font-semibold">{tooLate
      ? plural(ph({ unsentWork: unsentCount(state) }), { one: "# record was not sent in time, and the server no longer takes it.", other: "# records were not sent in time, and the server no longer takes them." })
      : plural(ph({ unsentWork: unsentCount(state) }), { one: "# record on this device has not been sent yet.", other: "# records on this device have not been sent yet." })}</p>
    <p>{tooLate ? t`Check those guests in again, then remove the records here.`
      : switchedOff ? t`Offline check-in is switched off for this event, so the server does not take them. Switch it on again before ${ph({ deadline })} to synchronize, or check those guests in again and remove the records here.`
      : t`The attendee list was removed from this device. Synchronize before ${ph({ deadline })}.`}</p>
    {state.refusal ? <p>{t`The server refused the last attempt: ${ph({ refusal: state.refusal })}`}</p> : null}
    {state.operations.length ? <details open={named}><summary className="cursor-pointer">{named ? t`Guests whose check-in was not sent` : t`Times these check-ins were recorded`}</summary>
      <ul className="mt-1 list-disc pl-5">{state.operations.map(item => <li key={item.operation_id} className="break-words">{names(item) ? <><strong>{names(item)}</strong> · </> : null}{new Date(item.reported_occurred_at).toLocaleString(formatLocale())}</li>)}</ul></details> : null}
  </div>;
}

/** What an earlier PIN sign-in did not send: staff check these guests in again and tick them off (decision 2341). */
export function CheckInAgain({ state, onDone, panelHeading }: { state: OfflineCheckInState; onDone: (operationId: string) => Promise<void>;
  /** Takes the focus after the last tick-off, when this list is gone. */
  panelHeading: RefObject<HTMLElement | null> }) {
  const heading = useRef<HTMLParagraphElement>(null);
  const lost = state.lost ?? [];
  if (!lost.length) return null;
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-2 text-warn-ink">
    {/* Appears with its text after a sync: spoken through the announcer (2178); focus returns here after a tick-off, while guests are left. */}
    <LiveStatus as="p" ref={heading} tabIndex={-1} className="font-semibold">{plural(ph({ lostRecords: lost.length }), {
      one: "# record from before the PIN was entered again can no longer be sent.", other: "# records from before the PIN was entered again can no longer be sent." })}</LiveStatus>
    <p>{t`Check these guests in again with their ticket, then tick them off here.`}</p>
    <ul className="grid gap-2">{lost.map(item => {
      const listed = findGuest(state.roster.registrations, item);
      const guest = (listed ?? findGuest(state.lostGuests ?? [], item))?.name || t`Name no longer on this device`;
      const recordedAt = new Date(item.occurred_at).toLocaleString(formatLocale());
      return <li key={item.operation_id} className="flex flex-wrap items-center justify-between gap-2 border-t border-warn pt-2">
        <span className="min-w-0 break-words"><strong>{guest}</strong><br />{item.checkin_token ? t`Checked in ${ph({ recordedAt })}` : t`Badge printed ${ph({ recordedAt })}`}
          {listed || isSendOnly(state) ? null : <span className="block">{t`Not on the current list: already checked in, or cancelled.`}</span>}</span>
        <button type="button" className="desk-button" aria-label={t`Tick off ${ph({ guest })}, ${ph({ recordedAt })}`}
          onClick={() => { void onDone(item.operation_id).then(() => (lost.length > 1 && heading.current || panelHeading.current)?.focus()); }}>{t`Tick off`}</button>
      </li>; })}</ul>
  </div>;
}

/** Without the name: the list it came from has ended, was removed or was withdrawn by the server. */
export function NotCheckedIn() {
  return <p role="alert" className="mt-3 rounded-md border border-warn bg-warn-soft p-2 font-semibold text-warn-ink">{t`The guest you scanned last was NOT checked in: the attendee list on this device can no longer be used. Download a new list and scan the ticket again. If that is not possible, ask the event organizer.`}</p>;
}

/** Roster expiry, queued count (bold) and last sync, each as one whole message. */
export function RosterStatus({ expiresAt, queued, lastSyncedAt }: { expiresAt: string; queued: number; lastSyncedAt: string | null }) {
  const expires = new Date(expiresAt).toLocaleString(formatLocale());
  if (!lastSyncedAt) return <p className="text-muted"><Trans>Expires {expires} · <strong className="text-ink">{queued}</strong> queued · Last sync never</Trans></p>;
  const lastSync = new Date(lastSyncedAt).toLocaleString(formatLocale());
  return <p className="text-muted"><Trans>Expires {expires} · <strong className="text-ink">{queued}</strong> queued · Last sync {lastSync}</Trans></p>;
}

/** Check-ins the server refused: whose, when and why, until the person says they have seen them (decision 2271). */
export function RefusedCheckIns({ state, onNoted }: { state: OfflineCheckInState; onNoted: () => void }) {
  const { conflicts } = state;
  const listed = [...state.roster.registrations, ...state.lostGuests ?? []];
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-2 text-warn-ink">
    <div role="alert"><strong>{plural(ph({ conflictsCount: conflicts.length }), { one: "# synchronization conflict", other: "# synchronization conflicts" })}</strong>
      <ul className="mt-1 list-disc pl-5">{conflicts.map(item => <li key={item.operation_id} className="break-words">
        {item.occurred_at ? <><strong>{findGuest(listed, item)?.name || t`No name on this device`}</strong> · {new Date(item.occurred_at).toLocaleString(formatLocale())}<br /></> : null}
        {offlineSyncOutcomeLabel(item.outcome)}</li>)}</ul></div>
    <div><button type="button" className="desk-button" onClick={onNoted}>{t`I have noted these`}</button></div>
  </div>;
}
