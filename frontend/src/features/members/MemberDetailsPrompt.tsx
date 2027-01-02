import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { Callout, ErrorText } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { MemberDetailsTask } from "./MemberDetailsTask";
import { detailsKey, ownDetails } from "./memberDetailsApi";

/**
 * The "complete your details" banner and its task (join package, decision 10). Compares what the space holds about the
 * member with the questions its join form currently requires; renders nothing while everything is on file, while the
 * space has the feature off (the server answers 404) or when the server refuses. Opens the task in place; a space that
 * holds incomplete members (`blocking`) opens it at once.
 */
export function MemberDetailsPrompt({ makerspaceId, enabled = true }: { makerspaceId: number; enabled?: boolean }) {
  const [asked, setAsked] = useState(false);
  const details = useQuery({ queryKey: detailsKey(makerspaceId), queryFn: () => ownDetails(makerspaceId), enabled, retry: false });
  const data = details.data;
  // An outage is retryable; a refusal or a switched-off feature stays silent, as documented above (decision 588).
  if (details.error && isRetryable(details.error)) return <ErrorText message={t`Couldn't check your details.`} onRetry={() => { void details.refetch(); }} />;
  if (!data || data.complete) return null;
  const open = asked || data.blocking;
  const names = data.missing.map(row => row.label).filter(Boolean).join(", ");
  return <section className="grid gap-3" aria-label={t`Complete your details`}>
    <Callout size="panel" tone="warn" lead={t`Your makerspace needs a few more details from you.`}
      body={names ? t`Still to answer: ${names}.` : undefined}
      action={open ? undefined : { label: t`Complete now`, onClick: () => setAsked(true) }} />
    {open ? <MemberDetailsTask makerspaceId={makerspaceId} status={data} onDone={() => setAsked(false)} /> : null}
  </section>;
}
