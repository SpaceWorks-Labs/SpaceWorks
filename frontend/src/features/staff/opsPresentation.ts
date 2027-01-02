import { t } from "@lingui/core/macro";
import type { MouseEvent } from "react";
import { useSearchParams } from "react-router-dom";
import type { QueryState, Tab } from "../../components/ui";
import { blockingError, refreshFailedCallout } from "../../components/layouts/refreshFailure";
import { isRetryable } from "../../lib/api/errors";

/** The layout owns tab rendering; callers retain URL state and client navigation. */
export function useOpsTabs(key: string, choices: { key: string; label: string; count?: number }[], fallback: string) {
  const [params, setParams] = useSearchParams();
  const active = choices.some(choice => choice.key === params.get(key)) ? params.get(key)! : fallback;
  const href = (value: string) => {
    const next = new URLSearchParams(params);
    next.set(key, value);
    return `?${next}`;
  };
  const select = (value: string) => setParams(current => {
    const next = new URLSearchParams(current);
    next.set(key, value);
    return next;
  });
  const onClickCapture = (event: MouseEvent<HTMLElement>) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>('a[href^="?"]');
    if (!anchor) return;
    const value = new URLSearchParams(anchor.getAttribute("href")!.slice(1)).get(key);
    if (!choices.some(choice => choice.key === value)) return;
    event.preventDefault();
    select(value!);
  };
  const tabs: Tab[] = choices.map(choice => ({ ...choice, href: href(choice.key) }));
  return { active, tabs, select, href, onClickCapture };
}

/** Use the same query status/error contract in each ops layout without moving its hooks. */
export function opsQueryState(query: { isLoading: boolean; error: unknown; data?: unknown; refetch: () => unknown }, resource: string): QueryState {
  // Decision 588: only an outage says "Try again" and offers Retry; a refusal shows its own explanation.
  // screens-06 F10: a refresh that fails keeps the rows already on screen and says they may be old.
  const failed = { ...query, data: query.data };
  return query.isLoading ? { status: "loading" } : !blockingError(failed) ? { status: "ready", notice: refreshFailedCallout(failed) }
    : isRetryable(query.error) ? { status: "error", error: t`Couldn't load ${resource}. Try again.`, onRetry: () => { void query.refetch(); } }
    : { status: "error", error: query.error instanceof Error ? query.error.message : t`You can't open ${resource} here.` };
}


/** Reads at render time, so the words follow the language. A code missing here is shown as its own words. */
function knownStatusLabel(status: string) {
  switch (status) {
    case "accepted": return t`Accepted`;
    case "active": return t`Active`;
    case "attended": return t`Attended`;
    case "cancelled": return t`Cancelled`;
    case "claimed": return t`Claimed`;
    case "closed": return t`Closed`;
    case "closed_with_issue": return t`Closed with issue`;
    case "completed": return t`Completed`;
    case "confirmed": return t`Confirmed`;
    case "done": return t`Done`;
    case "draft": return t`Draft`;
    case "expired": return t`Expired`;
    case "failed": return t`Failed`;
    case "fixed": return t`Fixed`;
    case "fulfilled": return t`Fulfilled`;
    case "in_progress": return t`In progress`;
    case "inactive": return t`Inactive`;
    case "invited": return t`Invited`;
    case "issued": return t`Issued`;
    case "lapsed": return t`Lapsed`;
    case "no_show": return t`No show`;
    case "offered": return t`Offered`;
    case "on_hold": return t`On hold`;
    case "open": return t`Open`;
    case "partially_returned": return t`Partially returned`;
    case "paused": return t`Paused`;
    case "pending": return t`Pending`;
    case "pending_approval": return t`Pending approval`;
    case "published": return t`Published`;
    case "queued": return t`Queued`;
    case "registered": return t`Registered`;
    case "rejected": return t`Rejected`;
    case "restricted": return t`Restricted`;
    case "returned": return t`Returned`;
    case "revoked": return t`Revoked`;
    case "scheduled": return t`Scheduled`;
    case "sending": return t`Sending`;
    case "sent": return t`Sent`;
    case "suspended": return t`Suspended`;
    case "waiting": return t`Waiting`;
    case "waitlisted": return t`Waitlisted`;
    default: return null;
  }
}

/** Keep canonical API status values unchanged while presenting sentence-case words. */
export function opsStatusLabel(status: string) {
  return knownStatusLabel(status) ?? status.replace(/_/g, " ").replace(/^\w/, letter => letter.toUpperCase());
}
