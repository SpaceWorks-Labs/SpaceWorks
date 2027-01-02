import { ph, t } from "@lingui/core/macro";

import { Callout } from "../../../components/ui";
import type { MemberCard } from "./api";

/** What the member needs to know about their card photo: waiting for staff, turned down (with the note), or stale on paper. */
export function CardPhotoStatus({ card }: { card: Pick<MemberCard, "photo_review_state" | "photo_review_note" | "photo_reprint_needed"> }) {
  if (card.photo_review_state === "pending") {
    return <div className="mt-4"><Callout size="panel" tone="warn" lead={t`Your photo is waiting for staff approval.`}
      body={t`It will not be printed on your card until it is approved.`} /></div>;
  }
  if (card.photo_review_state === "rejected") {
    return <div className="mt-4"><Callout size="panel" tone="danger" lead={t`Your photo was not accepted.`}
      body={card.photo_review_note ? t`Staff said: ${ph({ photoReviewNote: card.photo_review_note })}` : t`Upload a new photo.`} /></div>;
  }
  if (card.photo_reprint_needed) {
    return <div className="mt-4"><Callout size="panel" tone="warn" lead={t`Your photo changed after your card was printed.`}
      body={t`Your card still works. Ask the front desk to print it again with the new photo.`} /></div>;
  }
  return null;
}
