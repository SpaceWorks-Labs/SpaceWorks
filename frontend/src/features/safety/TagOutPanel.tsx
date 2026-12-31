import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import { Callout, ErrorBlock, StatusPill } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable, outcomeUnknown } from "../../lib/api/errors";
import { formatDateTime } from "../../lib/format";
import { useTagOut, useTagOutRelease, useTagOutStart, type TagOutRow } from "./api";
import { LockedOutBanner } from "./LockedOutBanner";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** Staff tab on a machine: tag it out with a reason, sign it off to release, and read the tag-out history. */
export function TagOutPanel({ makerspaceId, machineId }: { makerspaceId: number; machineId: number }) {
  const state = useTagOut(makerspaceId, machineId);
  const start = useTagOutStart(makerspaceId, machineId);
  const release = useTagOutRelease(makerspaceId, machineId);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  // aud-a11y-r4 F3: the form that was pressed leaves the screen on success, so say what happened and keep focus here.
  const [done, setDone] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const finish = (message: string) => { setDone(message); heading.current?.focus(); };
  useUnsavedWork([reason, note].some(Boolean));
  // A failed tag-out: say which of the two is true, as an alert, also when reading the state failed too.
  const failure = start.error ? <div role="alert"><Callout size="inline" tone="danger"
    lead={state.data?.current ? t`This machine is tagged out. Switch it off by hand and check it.`
      : outcomeUnknown(start.error) && (state.isFetching || state.error)
        ? t`We do not know whether this machine was tagged out. Switch it off by hand and check here.`
        : t`This machine is NOT tagged out. Switch it off by hand, then try again.`}
    body={start.error.message} /></div> : null;
  if (state.error) return <>{failure}<ErrorBlock error={state.error} resource={t`tag-out state`}
    onRetry={isRetryable(state.error) ? () => { void state.refetch(); } : undefined} /></>;
  if (!state.data) return state.isLoading ? <LogoLoader label={t`Loading tag-out…`} size={48} className="min-h-16 py-3" /> : null;
  const { current, history, can_tag_out: canTagOut, can_release: canRelease } = state.data;
  return <section className="grid gap-3" aria-labelledby={`tagout-${machineId}`}>
    <h3 id={`tagout-${machineId}`} ref={heading} tabIndex={-1} className="title-section focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">{t`Lockout / tag-out`}</h3>
    <LiveStatus className="text-sm font-semibold empty:sr-only">{done}</LiveStatus>
    {failure}
    {current ? <>
      <LockedOutBanner since={current.started_at} />
      {start.data?.may_still_run ? <Callout size="inline" tone="danger" lead={t`This machine may still be running. Go to it and check.`}
        body={start.data.unreachable ? t`Its adapter is revoked or switched off and cannot be reached. Go to the machine and switch it off by hand.`
          : start.data.stop_queued ? t`A stop was sent to its adapter, but it is not confirmed.` : t`A stop could not be sent for everything on it.`} />
        : <p className="text-sm text-muted">{t`A tag-out stops new starts from here. It does not tell whether the machine is running: check it.`}</p>}
      {start.data?.session_not_closed ? <Callout size="inline" tone="warn"
        lead={t`The machine is tagged out, but a session on it could not be closed. Check the machine's sessions.`} /> : null}
      {state.data.offline_access_until ? <Callout size="inline" tone="warn"
        lead={t`If its adapter has no connection, it may still let people in until ${ph({ until: formatDateTime(state.data.offline_access_until) })}. Secure the machine by hand.`} /> : null}
      <p className="text-sm">{current.reason}</p>
      <p className="text-sm text-muted">{t`Tagged out by ${ph({ startedByName: current.started_by_name ?? t`unknown` })}`}</p>
      {canRelease ? <form className="grid gap-2" onSubmit={event => { event.preventDefault();
        setDone(""); start.reset(); release.mutate({ note: note.trim() }, { onSuccess: () => { setNote(""); finish(t`This machine is released.`); } }); }}>
        <label className="eyebrow grid gap-1">{t`Sign-off note`}
          <input className="desk-input" maxLength={300} required value={note} onChange={event => setNote(event.target.value)} /></label>
        <button className="desk-button-primary w-fit" disabled={release.isPending || !note.trim()}>{t`Sign off and release`}</button>
        {release.error ? <p role="alert" className="text-sm text-danger">{release.error.message}</p> : null}
      </form> : <p className="text-sm text-muted">{t`A machine manager must sign this off to release it.`}</p>}
    </> : canTagOut ? <form className="grid gap-2" onSubmit={event => { event.preventDefault();
      setDone(""); start.mutate({ reason: reason.trim() }, { onSuccess: data => { setReason(""); finish(data.may_still_run ? t`This machine is locked out. It may still be running: check it.` : t`This machine is locked out.`); } }); }}>
      <label className="eyebrow grid gap-1">{t`Reason`}
        <input className="desk-input" maxLength={300} required value={reason} onChange={event => setReason(event.target.value)} /></label>
      <button className="desk-button-primary w-fit" disabled={start.isPending || !reason.trim()}>{t`Tag out machine`}</button>
    </form> : null}
    <TagOutHistory rows={history.filter((row: TagOutRow) => row.ended_at)} />
  </section>;
}

function TagOutHistory({ rows }: { rows: TagOutRow[] }) {
  if (!rows.length) return <p className="text-sm text-muted">{t`No earlier tag-outs.`}</p>;
  return <ul className="grid gap-2" aria-label={t`Tag-out history`}>{rows.map(row =>
    <li key={row.id} className="grid gap-1 rounded-xl border border-line p-3">
      <div className="flex flex-wrap items-center gap-2"><StatusPill tone="neutral" label={t`Released`} />
        <span className="text-sm text-muted">{formatDateTime(row.started_at)}{row.ended_at ? ` ${t`to`} ${formatDateTime(row.ended_at)}` : ""}</span></div>
      <p className="text-sm">{row.reason}</p>
      <p className="text-sm text-muted">{t`Tagged out by ${ph({ startedByName: row.started_by_name ?? t`unknown` })}, released by ${ph({ endedByName: row.ended_by_name ?? t`unknown` })}`}</p>
    </li>)}</ul>;
}
