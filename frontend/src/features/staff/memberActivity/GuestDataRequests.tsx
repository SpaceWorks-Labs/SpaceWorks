import { t } from "@lingui/core/macro";
import { useState } from "react";

import { PersonDataRequests } from "./PersonDataRequests";

/** Decision 2363: a walk-in with only a guest pass has no member page, so their data requests open from the pass. Nothing is loaded before. */
export function GuestDataRequests({ makerspaceId, userId, name }: { makerspaceId: number; userId: number; name: string }) {
  const [open, setOpen] = useState(false);
  return <div className="grid w-full gap-3">
    <button type="button" className="desk-button-ghost min-h-11 justify-self-start" aria-expanded={open} aria-label={t`Data requests of ${name}`}
      onClick={() => setOpen(!open)}>{t`Data requests`}</button>
    {open ? <PersonDataRequests makerspaceId={makerspaceId} userId={userId} /> : null}
  </div>;
}
