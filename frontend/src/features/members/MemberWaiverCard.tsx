import { ph, t } from "@lingui/core/macro";

import { ErrorBlock } from "../../components/ui";
import { formatDate } from "../../lib/format";

export type Waiver = { has_waiver: boolean; body?: string; version?: string; accepted_at?: string };

/** The current waiver text. `onAccept` is absent for an applicant who only reads it before joining. */
export function MemberWaiverCard({ waiver, required, pending, error, onAccept }: {
  waiver: Waiver; required?: boolean; pending?: boolean; error?: unknown; onAccept?: () => void;
}) {
  const version = waiver.version ?? "";
  const acceptedOn = waiver.accepted_at ? formatDate(waiver.accepted_at) : "";
  return <section id="current-waiver" className="desk-panel p-5">
    <h2 className="title-panel">{t`Current waiver (${ph({ version })})`}</h2>
    <p className="mt-3 max-w-prose whitespace-pre-wrap break-words text-sm text-muted">{waiver.body}</p>
    {onAccept && required ? <button className="desk-button-brand mt-4" disabled={pending} onClick={onAccept} type="button">{t`Accept waiver`}</button> : null}
    {onAccept ? <ErrorBlock className="mt-3" error={error ?? null} onRetry={onAccept} /> : null}
    {onAccept && !required ? <p className="mt-3 text-sm text-success-ink">{acceptedOn ? t`Accepted version ${ph({ version })} on ${ph({ acceptedOn })}.` : t`Current waiver acceptance is on file.`}</p> : null}
  </section>;
}
