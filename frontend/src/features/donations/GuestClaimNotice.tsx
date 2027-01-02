import { ph, t } from "@lingui/core/macro";

import { formatCalendarDate } from "../../lib/format";
import { claimIsOpen, type OfflineClaim } from "./donationsApi";

/** DEFECTS-UXA B2: what the giver already told the space about an offline payment, read back from the gift link. */
export function GuestClaimNotice({ claim }: { claim: OfflineClaim }) {
  const day = formatCalendarDate(claim.paid_on);
  const open = claimIsOpen(claim);
  const rejected = !open && claim.status === "rejected";
  // line-web-02-r7 F1 (WCAG 2.2 SC 4.1.3): one status node for every claim state, sr-only while it has nothing to say,
  // so a refetch that moves the claim from open to rejected changes text inside a live region and is announced once.
  return <div role="status" className={open || rejected ? "rounded-xl border border-line bg-surface p-3 text-sm" : "sr-only"}>
    {open ? <p>{t`You told the space you paid on ${day} (reference ${ph({ reference: claim.reference })}). They will confirm it and send your receipt.`}</p> : null}
    {rejected ? <p>{t`The space couldn't match the payment you reported on ${day} (reference ${ph({ reference: claim.reference })}).`}</p> : null}
    {rejected && claim.decision_note ? <p className="mt-1 text-muted">{claim.decision_note}</p> : null}
  </div>;
}
