import { isRetryable } from "../../../lib/api/errors";
import { useRequestQueue, type RequestQueueFilters } from "./requestQueueApi";
import { distinctQueues, effectiveOrdering, REQUEST_TABS, resolveRequestTab, type RequestTab } from "./requestTabs";

/** URL list state -> the filters every queue query receives. */
export function queueFiltersFromValues(values: Record<string, string>): RequestQueueFilters {
  return { status: values.status, product: values.item, createdAfter: values.from, createdBefore: values.to,
    due: values.due === "today" || values.due === "soon" ? values.due : "" };
}

export function useRequestQueues(makerspaceId: number, values: Record<string, string>, visible: RequestTab[], search: string,
  setPage: (page: number, key: string) => void) {
  values = { ...values, id: values.id || (!values.queue ? values.request : "") };
  const resolved = resolveRequestTab(values, visible);
  const probing = resolved === "resolve-id";
  const filters = probing ? {} : queueFiltersFromValues(values);
  const options = (tab: RequestTab) => ({
    id: values.id, page: probing ? 1 : Number(values[`${tab}Page`]),
    ordering: probing ? "" : effectiveOrdering(tab, values.ordering), search: probing ? "" : search,
    onPageChange: (page: number) => setPage(page, `${tab}Page`),
    enabled: visible.includes(tab) && ((probing && tab !== "overdue") || resolved === tab || (resolved === "all" && tab !== "overdue")),
  });
  // Keep the established query-key prefixes so accept, issue, return and renew refresh these lists.
  const pending = useRequestQueue(makerspaceId, "pending", filters, options("pending"));
  const accepted = useRequestQueue(makerspaceId, "accepted", filters, options("accepted"));
  const active = useRequestQueue(makerspaceId, "active", filters, options("active"));
  const overdue = useRequestQueue(makerspaceId, "overdue", filters, options("overdue"));
  const history = useRequestQueue(makerspaceId, "history", filters, options("history"));
  // The Overdue tab's badge: page one of the plain overdue list. It is the very query the tab opens
  // with (same key), so TanStack Query shares it rather than fetching twice.
  const overdueBadge = useRequestQueue(makerspaceId, "overdue", {}, { page: 1, ordering: effectiveOrdering("overdue", ""),
    enabled: visible.includes("overdue") && !probing });
  const queries = { pending, accepted, active, overdue, history };
  const probes = distinctQueues(visible).map(tab => queries[tab]);
  const finding = probing && probes.some(query => query.isPending || query.isPlaceholderData);
  const found = probing && !finding ? REQUEST_TABS.find(tab => tab !== "overdue" && visible.includes(tab) && queries[tab].results.length > 0) : undefined;
  const probeError = probing && !finding && !found && probes.some(query => query.isError);
  const notFound = probing && !finding && !found && !probeError;
  const tab = found ?? (probing ? visible[0] : resolved);
  // In the "all" view every distinct visible queue is on screen; otherwise just the selected one.
  const involved: RequestTab[] = tab === "all" ? distinctQueues(visible) : [tab ?? "pending"];
  const selected = queries[involved[0] ?? "pending"];
  const overdueCount = overdueBadge.isSuccess ? overdueBadge.count : undefined;
  // The badge is its own request (the plain overdue list), so a page-level Retry must re-send it too (decision 588).
  const retryBadge = () => { if (overdueBadge.isError && isRetryable(overdueBadge.error)) void overdueBadge.refetch(); };
  const retry = () => { distinctQueues(visible).forEach(key => { void queries[key].refetch(); }); retryBadge(); };
  return { tab, selected, queries, involved, finding, found, probeError, notFound, retry, retryBadge, overdueCount };
}
