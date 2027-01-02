import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

import { ErrorBlock } from "../../components/ui";
import type { MemberWaiverResponse } from "../../generated/api";
import { formatDate } from "../../lib/format";

export type Waiver = MemberWaiverResponse;

/** The current waiver text. `onAccept` is absent for an applicant who only reads it before joining. */
export function MemberWaiverCard({ waiver, required, pending, error, onAccept }: {
  waiver: Waiver; required?: boolean; pending?: boolean; error?: unknown; onAccept?: () => void;
}) {
  const version = waiver.version ?? "";
  const acceptedOn = waiver.accepted_at ? formatDate(waiver.accepted_at) : "";
  // The card appears only after its text has loaded, so a link to it finds nothing to jump to: move there once now.
  const heading = useRef<HTMLHeadingElement>(null);
  const { hash, key } = useLocation();
  useEffect(() => {
    if (hash !== "#current-waiver") return;
    heading.current?.scrollIntoView?.({ block: "start" });
    heading.current?.focus({ preventScroll: true });
  }, [hash, key]);
  return <section id="current-waiver" className="desk-panel p-5">
    <h2 ref={heading} tabIndex={-1} className="title-panel scroll-mt-24">{t`Current waiver (${ph({ version })})`}</h2>
    <p className="mt-3 max-w-prose whitespace-pre-wrap break-words text-sm text-muted">{waiver.body}</p>
    {onAccept && required ? <button className="desk-button-brand mt-4" disabled={pending} onClick={onAccept} type="button">{t`Accept waiver`}</button> : null}
    {onAccept ? <ErrorBlock className="mt-3" error={error ?? null} onRetry={onAccept} /> : null}
    {onAccept && !required ? <p className="mt-3 text-sm text-success-ink">{acceptedOn ? t`Accepted version ${ph({ version })} on ${ph({ acceptedOn })}.` : t`Current waiver acceptance is on file.`}</p> : null}
  </section>;
}
