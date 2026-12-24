import { t } from "@lingui/core/macro";

import { Callout } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api/errors";
import type { MinorProfile } from "../api";

/** The current record, when a change was refused because someone else saved the record first (screens-07 r4 F1). */
export function changedMinor(error: unknown): MinorProfile | null {
  return error instanceof StructuredApiError && error.code === "stale_minor_version" && error.body.current ? error.body.current as MinorProfile : null;
}

export function ChangedMinorNotice({ minor }: { minor: MinorProfile }) {
  const guardian = [minor.guardian_name || minor.guardian_account_name, minor.guardian_email, minor.guardian_phone].filter(Boolean).join(" \u00b7 ");
  const body = minor.cleared_at ? t`This person is no longer recorded as a minor.`
    : guardian ? t`The guardian on record is now: ${guardian}. What you typed is kept. Check it, then save again.`
    : t`There is no guardian on record now. What you typed is kept. Check it, then save again.`;
  return <div role="alert"><Callout size="inline" tone="warn" lead={t`Someone else changed this record, so nothing was saved.`} body={body} /></div>;
}
