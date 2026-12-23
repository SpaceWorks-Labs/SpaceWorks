import { t } from "@lingui/core/macro";

import { isRetryable } from "../../lib/api/errors";
import type { CalloutProps } from "../ui/types";

type RefreshableQuery = { data: unknown; error: unknown; refetch: () => unknown };

/**
 * One rule for "the refetch failed but we still have data": an outage keeps what already loaded, and a
 * refusal (403, 404) or a first load that failed is the page's error. TanStack Query sets `error` in both cases.
 */
export const blockingError = (query: Pick<RefreshableQuery, "data" | "error">) =>
  query.error && (query.data === undefined || !isRetryable(query.error)) ? query.error : null;

/** Says the kept data may be old, with a way to try again. */
export function refreshFailedCallout(query: RefreshableQuery): CalloutProps | undefined {
  if (!query.error || blockingError(query)) return undefined;
  return { size: "inline", tone: "warn", lead: t`Couldn't refresh.`, body: t`What you see may be out of date.`,
    action: { label: t`Try again`, onClick: () => { void query.refetch(); } } };
}
