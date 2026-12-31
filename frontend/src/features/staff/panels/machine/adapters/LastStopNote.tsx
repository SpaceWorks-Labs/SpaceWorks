import { ph, t } from "@lingui/core/macro";

import { Callout } from "../../../../../components/ui";
import { useStatusAnnouncement } from "../../../../../components/ui/EmptyState";
import { formatRelativeTime } from "../../../../../components/ui/RelativeTime";
import { formatTime } from "../../../../../lib/format";

/** What the server says about the last stop of a target (decision 2411). `last_stop_at` is null after a day, or once a start was carried out. */
export type LastStop = {
  last_stop_id?: string | null; last_stop_at?: string | null; last_stop_age_seconds?: number | null;
  /** The reader's own stop came after the one pointed out. */
  last_stop_before_yours?: boolean;
  /** Set while the machine is tagged out: the server refuses every start. */
  tagged_out_since?: string | null;
};

/** Stands where a machine is started while it is tagged out; the disabled buttons point at it (`id`). */
export function TaggedOutNote({ id, announce = true }: { id?: string; announce?: boolean }) {
  const lead = t`This machine is tagged out for safety and cannot be started.`;
  // Said once also when the tag-out arrives under an open screen, where the focused start button goes dead.
  const role = useStatusAnnouncement(announce ? lead : undefined);
  return <div id={id} className="mt-3 basis-full">
    <Callout size="inline" tone="danger" role={announce ? role : undefined} lead={lead}
      body={t`Somebody who manages the machine can release it with a sign-off note, on the machine's page.`} />
  </div>;
}

/** Any fixed moment: only the distance between the two dates is worded. */
const NOON = Date.UTC(2000, 0, 1, 12);

/**
 * One line where a machine is started: somebody stopped it a short while ago. The age is the server's, never the
 * browser's clock. A screen reader is told once for each stop (`announce`), with the stop's time, which does not change
 * while the screen is read again; the visible "... ago" is not read out by itself.
 */
export function LastStopNote({ stop, announce }: { stop: LastStop | undefined; announce: boolean }) {
  const at = stop?.last_stop_at;
  const age = stop?.last_stop_age_seconds ?? 0;
  const spoken = announce && at ? t`A stop was made at ${ph({ time: formatTime(at) })}. Look at the machine before you start it.` : undefined;
  const role = useStatusAnnouncement(spoken);
  if (!at) return null;
  const ago = formatRelativeTime(new Date(NOON - age * 1000), new Date(NOON), true);
  return <div className="mt-3 basis-full">
    <Callout size="inline" tone="warn" role={announce ? role : undefined}
      lead={stop.last_stop_before_yours ? t`A stop before yours: ${ago}. Look at the machine before you start it.`
        : t`Last stop: ${ago}. Look at the machine before you start it.`} />
  </div>;
}
