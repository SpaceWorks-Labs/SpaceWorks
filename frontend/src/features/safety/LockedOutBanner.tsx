import { ph, t } from "@lingui/core/macro";

import { StatusPill } from "../../components/ui";
import { formatDateTime } from "../../lib/format";

/** The member-facing notice on a machine held out for safety: no booking, session or job until staff sign it off. */
export function LockedOutBanner({ since }: { since?: string | null }) {
  // A standing state of the machine, read with the page, not a message (aud-a11y-r3 F1).
  return <div className="grid gap-1 rounded-xl border border-line bg-surface p-3">
    <StatusPill tone="danger" label={t`Locked out`} />
    <p className="text-sm">{t`This machine is locked out for safety. It cannot be booked or used until staff release it.`}</p>
    {since ? <p className="text-sm text-muted">{t`Since ${ph({ since: formatDateTime(since) })}`}</p> : null}
  </div>;
}
