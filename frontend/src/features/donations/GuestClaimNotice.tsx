import { t } from "@lingui/core/macro";

import { formatCalendarDate } from "../../lib/format";
import { claimIsOpen, type OfflineClaim } from "./donationsApi";

/** DEFECTS-UXA B2: what the giver already told the space about an offline payment, read back from the gift link. */
export function GuestClaimNotice({ claim }: { claim: OfflineClaim }) {
  const day = formatCalendarDate(claim.paid_on);
  if (claimIsOpen(claim)) {
    return <p role="status" className="rounded-xl border border-line bg-surface p-3 text-sm">
      {t`You told the space you paid on ${day} (reference ${claim.reference}). They will confirm it and send your receipt.`}</p>;
  }
  if (claim.status !== "rejected") return null;
  return <div role="status" className="rounded-xl border border-line bg-surface p-3 text-sm">
    <p>{t`The space couldn't match the payment you reported on ${day} (reference ${claim.reference}).`}</p>
    {claim.decision_note ? <p className="mt-1 text-muted">{claim.decision_note}</p> : null}
  </div>;
}
