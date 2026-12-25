import { t } from "@lingui/core/macro";

import { Callout } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api/errors";
import type { MinorProfile } from "../api";

const REFUSED = ["stale_minor_version", "minor_already_recorded"];

/** The current record, when someone else saved it first (screens-07 r4 F1) or the person was already recorded (r5 F1). */
export function changedMinor(error: unknown): MinorProfile | null {
  return error instanceof StructuredApiError && REFUSED.includes(error.code ?? "") && error.body.current ? error.body.current as MinorProfile : null;
}

export const alreadyRecorded = (error: unknown) => error instanceof StructuredApiError && error.code === "minor_already_recorded";

/** `already`: staff recorded somebody who has a record; otherwise the record changed while they were editing it.
 *  `summary`: what the record says now, where nothing was typed that could be kept (screens-07 r5 F5). */
export function ChangedMinorNotice({ minor, already = false, summary }: { minor: MinorProfile; already?: boolean; summary?: string }) {
  const guardian = [minor.guardian_name || minor.guardian_account_name, minor.guardian_email, minor.guardian_phone].filter(Boolean).join(" \u00b7 ");
  const name = minor.user_name;
  if (already && minor.cleared_at) {
    return <div role="alert"><Callout size="inline" tone="warn" lead={t`${name} was recorded before and is marked as no longer a minor. This is that record.`}
      body={minor.current_consent_id === null ? t`Nothing was saved yet. Saving records them as a minor again, with the guardian shown here.`
        : t`Nothing was saved yet. Saving records them as a minor again, with the guardian shown here, and the consent on file counts again.`} /></div>;
  }
  const body = minor.cleared_at ? t`This person is no longer recorded as a minor.`
    : summary ? t`The record now says: ${summary}. Check it before you go on.`
    : guardian ? t`The guardian on record is now: ${guardian}. What you typed is kept. Check it, then save again.`
    : t`There is no guardian on record now. What you typed is kept. Check it, then save again.`;
  return <div role="alert"><Callout size="inline" tone="warn" lead={already ? t`${name} is already recorded. This is the current record.` : t`Someone else changed this record, so nothing was saved.`} body={body} /></div>;
}
