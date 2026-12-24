import { ph, plural, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";

import { formatLocale } from "../../lib/format";
import { offlineSyncOutcomeLabel } from "./checkInLabels";
import type { SyncOutcome } from "./eventCheckInOfflineApi";
import { unsentCount, type OfflineCheckInState } from "./eventCheckInOfflineStore";

/** What is left once the attendee list is gone: never removed without a word (decision 2271). */
export function UnsentWork({ state, tooLate, switchedOff }: { state: OfflineCheckInState; tooLate: boolean; switchedOff: boolean }) {
  const deadline = new Date(state.roster.sync_deadline).toLocaleString(formatLocale());
  if (!unsentCount(state)) return switchedOff ? null : <p className="text-muted">{t`Everything on this device was sent. Download the roster to scan again.`}</p>;
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-2 text-warn-ink">
    <p className="font-semibold">{tooLate
      ? plural(ph({ unsentWork: unsentCount(state) }), { one: "# record was not sent in time, and the server no longer takes it.", other: "# records were not sent in time, and the server no longer takes them." })
      : plural(ph({ unsentWork: unsentCount(state) }), { one: "# record on this device has not been sent yet.", other: "# records on this device have not been sent yet." })}</p>
    <p>{tooLate ? t`Check those guests in again, then remove the records here.`
      : switchedOff ? t`Offline check-in is switched off for this event, so the server does not take them. Switch it on again before ${ph({ deadline })} to synchronize, or check those guests in again and remove the records here.`
      : t`The attendee list was removed from this device. Synchronize before ${ph({ deadline })}.`}</p>
    {state.refusal ? <p>{t`The server refused the last attempt: ${ph({ refusal: state.refusal })}`}</p> : null}
    {state.operations.length ? <details><summary className="cursor-pointer">{t`Times these check-ins were recorded`}</summary>
      <ul className="mt-1 list-disc pl-5">{state.operations.map(item => <li key={item.operation_id}>{new Date(item.reported_occurred_at).toLocaleString(formatLocale())}</li>)}</ul></details> : null}
  </div>;
}

/** Roster expiry, queued count (bold) and last sync, each as one whole message. */
export function RosterStatus({ expiresAt, queued, lastSyncedAt }: { expiresAt: string; queued: number; lastSyncedAt: string | null }) {
  const expires = new Date(expiresAt).toLocaleString(formatLocale());
  if (!lastSyncedAt) return <p className="text-muted"><Trans>Expires {expires} · <strong className="text-ink">{queued}</strong> queued · Last sync never</Trans></p>;
  const lastSync = new Date(lastSyncedAt).toLocaleString(formatLocale());
  return <p className="text-muted"><Trans>Expires {expires} · <strong className="text-ink">{queued}</strong> queued · Last sync {lastSync}</Trans></p>;
}

/** Check-ins the server refused: shown until the person says they have seen them (decision 2271). */
export function RefusedCheckIns({ conflicts, onNoted }: { conflicts: SyncOutcome[]; onNoted: () => void }) {
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-2 text-warn-ink">
    <div role="alert"><strong>{plural(ph({ conflictsCount: conflicts.length }), { one: "# synchronization conflict", other: "# synchronization conflicts" })}</strong>
      <ul className="mt-1 list-disc pl-5">{conflicts.map(item => <li key={item.operation_id}>{offlineSyncOutcomeLabel(item.outcome)}</li>)}</ul></div>
    <div><button type="button" className="desk-button" onClick={onNoted}>{t`I have noted these`}</button></div>
  </div>;
}
