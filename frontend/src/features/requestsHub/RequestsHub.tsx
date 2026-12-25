import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { ListLayout } from "../../components/layouts";
import { blockingError, refreshFailedCallout } from "../../components/layouts/refreshFailure";
import { isRetryable } from "../../lib/api/errors";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useUrlListState } from "../../lib/useUrlListState";
import type { Makerspace } from "../staff/panels/shared";
import { HubFilterControls, HubSort, hubTabs } from "./RequestsHubFilters";
import { RequestsHubRow } from "./RequestsHubRow";
import { NO_HUB_FILTERS, useRequestsHub, type HubFilters } from "./requestsHubApi";
import { statusLabel, typePlural } from "./requestsHubLabels";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Props = { makerspace: Pick<Makerspace, "id" | "slug">; allowedTabs?: readonly string[]; guestOnly: boolean;
  singleTenantLocked: boolean };

/**
 * DEEP-UX-5: one page for everything waiting on this person's decision -- borrow requests, applications,
 * bookings, registrations, jobs, repairs, refunds, claims and payouts. The server lists only the types this
 * person's own actions cover (the Space Manager holds them all), so the page needs no role logic of its own.
 * Filters live in the URL: Back/Forward, reload and a shared link restore the same list.
 */
export function RequestsHub({ makerspace, allowedTabs, guestOnly, singleTenantLocked }: Props) {
  // `who` is the requester's display name for the chip; it is presentation only and never sent to the API.
  const list = useUrlListState({ ...NO_HUB_FILTERS, who: "" });
  const { who, ...values } = list.values as HubFilters & { who: string };
  const [search, setSearch] = useState(values.q);
  const typed = useDebouncedValue(search, 300);
  // Commit the debounced search to the URL once, rather than one history entry per keystroke.
  useEffect(() => { if (typed !== values.q) list.setFilter("q", typed); }, [typed]); // eslint-disable-line react-hooks/exhaustive-deps
  // Back/Forward or a link changed the URL's search: the box follows it. Our own commit above leaves
  // `values.q === typed`, so typing is never overwritten.
  useEffect(() => { if (values.q !== typed) setSearch(values.q); }, [values.q]); // eslint-disable-line react-hooks/exhaustive-deps
  // Only the API's own keys reach the query (the list state also carries presentation keys).
  const filters = Object.fromEntries(Object.keys(NO_HUB_FILTERS).map(key => [key, values[key as keyof HubFilters] ?? ""])) as HubFilters;
  const hub = useRequestsHub(makerspace.id, filters);
  const data = hub.data;
  const types = data?.types ?? [];
  const routing = { slug: makerspace.slug, guestOnly, singleTenantLocked, allowedTabs };
  const clear = () => { setSearch(""); list.update({ ...NO_HUB_FILTERS, who: "" }); };
  const chips = [
    ...(values.status ? [{ key: "status", label: statusLabel(values.status), onRemove: () => list.setFilter("status", "") }] : []),
    ...(values.requester ? [{ key: "requester", label: who ? t`From ${who}` : t`From one person`, onRemove: () => list.update({ requester: "", who: "" }) }] : []),
    ...(values.assigned ? [{ key: "assigned", label: values.assigned === "me" ? t`Assigned to me` : values.assigned === "unassigned" ? t`Unassigned` : t`Assigned`, onRemove: () => list.setFilter("assigned", "") }] : []),
    ...(values.overdue ? [{ key: "overdue", label: t`Overdue only`, onRemove: () => list.setFilter("overdue", "") }] : []),
    ...(values.created_after ? [{ key: "after", label: t`Asked from ${ph({ createdAfter: values.created_after })}`, onRemove: () => list.setFilter("created_after", "") }] : []),
    ...(values.created_before ? [{ key: "before", label: t`Asked until ${ph({ createdBefore: values.created_before })}`, onRemove: () => list.setFilter("created_before", "") }] : []),
  ];
  const filtered = chips.length > 0 || Boolean(values.q || values.type);
  const failed = data?.errors.length ? data.errors.map(typePlural).join(", ") : "";
  return <ListLayout
    header={{ title: t`Requests`, subtitle: t`Everything waiting for your decision, across the areas you look after.`,
      meta: data ? <LiveStatus as="span">{t`${ph({ total: data.total })} waiting`}</LiveStatus> : undefined }}
    callout={failed ? { size: "inline", tone: "warn", lead: t`Some requests couldn't load: ${failed}.`,
      body: t`Everything else is listed. Try again in a moment.`, action: { label: t`Try again`, onClick: () => { void hub.refetch(); } } } : refreshFailedCallout(hub)}
    filters={{
      search: { label: t`Search requests`, value: search, onChange: setSearch, placeholder: t`Name, item, event or number` },
      sort: <HubSort value={values.ordering} onChange={value => list.setFilter("ordering", value)} />,
      controls: <HubFilterControls types={types} values={values} onChange={list.setFilter} />,
      activeCount: chips.length,
      chips, onClear: clear,
    }}
    // Counts per type as the shared tab strip: "All" plus every type with something waiting (or chosen).
    tabs={hubTabs(types, data?.total ?? 0, values.type)} activeTab={values.type || "all"}
    onTabChange={key => list.update({ type: key === "all" ? "" : key, status: "" })}
    state={hub.isLoading ? { status: "loading" } : blockingError(hub)
      ? { status: "error", error: hub.error instanceof Error ? hub.error.message : t`Couldn't load requests.`,
        onRetry: isRetryable(hub.error) ? () => { void hub.refetch(); } : undefined }
      : { status: "ready" }}
    isEmpty={!data?.results.length} filtered={filtered}
    empty={{ message: t`Nothing is waiting on you. New requests, applications and approvals land here as they arrive.` }}
    filteredEmpty={{ message: t`Nothing waiting matches these filters.`, action: { label: t`Clear filters`, onClick: clear } }}
    pagination={{ page: list.page, pageSize: data?.page_size ?? 24, count: data?.count ?? 0, onChange: list.setPage, query: hub, onGone: list.replacePage }}
    body={{ kind: "rows", rows: (data?.results ?? []).map(row => <RequestsHubRow key={`${row.type}:${row.id}`} row={row}
      makerspaceId={makerspace.id} routing={routing} onOnlyRequester={(id, name) => list.update({ requester: String(id), who: name })} />) }} />;
}
