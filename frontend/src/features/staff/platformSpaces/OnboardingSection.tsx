import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { EmptyState, ErrorText, Field, ListRow, Pagination, RelativeTime, SearchField, StatusPill } from "../../../components/ui";
import { HostingRequestDrawer } from "./HostingRequestDrawer";
import { hostingStatusLabels, isSelfHost, requestedKind, useHostingRequests, type HostingRequestState } from "./onboardingApi";
import { spaceNounTitle, type SpaceKind } from "../../../lib/spaceNoun";
import { PAGE_SIZE } from "./spacesApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { useStepBackPage } from "../../../lib/useStepBackPage";

export const SELF_HOST_NOTE = () => t`Onboarding requests appear once this install hosts other makerspaces (set the platform domain).`;

/** The managed-hosting queue. A self-hosted deployment answers 404, and the section shrinks to one line. */
export function OnboardingSection() {
  const [status, setStatus] = useState("submitted");
  const [kind, setKind] = useState<SpaceKind | "">("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const term = useDebouncedValue(search.trim(), 300);
  const list = useHostingRequests(status, page, kind, term);
  useStepBackPage(list, page, setPage);
  if (isSelfHost(list.error)) return <p className="text-sm text-muted">{SELF_HOST_NOTE()}</p>;
  // The server filters by `requested_kind`; this repeats it on the page so an older server never mixes kinds in.
  const rows = (list.data?.results ?? []).filter(row => !kind || requestedKind(row) === kind);
  return <div className="grid gap-4">
    <div className="flex flex-wrap gap-4">
      <Field label={t`Search by applicant, email or space name`} className="w-full max-w-xs">
        <SearchField className="desk-input" value={search} onChange={event => { setSearch(event.target.value); setPage(1); }} />
      </Field>
      <Field label={t`Status`} className="w-full max-w-xs">
        <select className="desk-input" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
          <option value="">{t`Every status`}</option>
          {(Object.entries(hostingStatusLabels()) as [HostingRequestState, string][]).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </Field>
      <Field label={t`Kind`} className="w-full max-w-xs">
        <select className="desk-input" value={kind} onChange={event => { setKind(event.target.value as SpaceKind | ""); setPage(1); }}>
          <option value="">{t`Makerspaces and organizations`}</option>
          <option value="makerspace">{t`Makerspaces`}</option>
          <option value="organization">{t`Organizations`}</option>
        </select>
      </Field>
    </div>
    {list.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" />
      : list.isError ? <ErrorText resource={t`hosting requests`} onRetry={isRetryable(list.error) ? () => { void list.refetch(); } : undefined} />
      : !rows.length ? <EmptyState message={term ? t`No hosting requests match your search.` : t`No hosting requests with this status.`} />
      : <div className="grid gap-3">{rows.map(row => <ListRow key={row.id} title={row.space_name} onClick={() => setOpenId(row.id)}
        meta={<>{[spaceNounTitle(requestedKind(row)), row.applicant_name, row.location,
          row.expected_members ? plural(ph({ expectedMembers: row.expected_members }), { one: "# expected member", other: "# expected members" }) : ""]
          .filter(Boolean).join(" · ")} · <RelativeTime date={row.created_at} /></>}
        right={<StatusPill label={hostingStatusLabels()[row.status] ?? row.status} tone={row.status === "rejected" ? "danger" : row.status === "accepted" ? "success" : "warn"} />} />)}</div>}
    <Pagination page={page} totalPages={Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))} onChange={setPage}
      count={list.data?.count} pageSize={PAGE_SIZE} disabled={list.isFetching || term !== search.trim()} />
    {openId !== null ? <HostingRequestDrawer id={openId} onClose={() => setOpenId(null)} /> : null}
  </div>;
}
