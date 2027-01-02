import { t } from "@lingui/core/macro";

import { useCrossLink } from "../crossLinks/staffHref";
import { refundQueueQuery } from "./refundsApi";

/**
 * Persona-fx-events F10: cancelling an event promises refund cases for paid places; this is the way to them,
 * the refund queue narrowed to this event. Shown only to people who can open the Refunds tab (decision 224).
 */
export function EventRefundsLink({ eventId }: { eventId: number }) {
  const href = useCrossLink()("refunds", refundQueueQuery("open", eventId));
  if (!href) return null;
  return <p className="text-sm text-muted">
    {t`Paid places of a cancelled event are owed money back once staff approve each refund.`}{" "}
    <a className="desk-link" href={href}>{t`Review refunds for this event`}</a>
  </p>;
}
