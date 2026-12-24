import { plural, t } from "@lingui/core/macro";
import type { AccountEmail } from "./emailChangeApi";

/**
 * Said before the address changes (decision 2307): the old mailbox can bring the old address back, so it
 * must be the person's own. An address that was never confirmed has no such link.
 */
export function OldAddressWarning({ profile }: { profile?: AccountEmail }) {
  if (profile && (!profile.email || !profile.email_verified)) return null;
  const days = profile?.email_undo_days;
  return <p className="text-sm text-ink">{days
    ? plural(days, {
      one: "For # day after the change, whoever reads your old mailbox can bring the old address back. If someone else may have access to it, secure that mailbox first.",
      other: "For # days after the change, whoever reads your old mailbox can bring the old address back. If someone else may have access to it, secure that mailbox first." })
    : t({ id: "auth.emailChange.oldMailbox", message: "For some days after the change, whoever reads your old mailbox can bring the old address back. If someone else may have access to it, secure that mailbox first." })}</p>;
}
