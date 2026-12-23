import { t } from "@lingui/core/macro";

import { SegmentedControl } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { SearchField } from "../../../components/ui/SearchField";
import type { useUrlListState } from "../../../lib/useUrlListState";
import { applicationStates } from "./membershipApplications";

const STAFF_ONLY_STATES = ["invited", "active", "revoked", "expired", "canceled", ""];

/**
 * Stage, search and sort of the Members > Requests queue. DEEP-UX-3: the queue reads as named stages (New, Waiting
 * for payment, Approved...), not raw state codes. Rendered in the list's `filters` slot, outside the loading boundary,
 * so typing in the search never loses the field (screens-01b F8).
 */
export function ApplicationFilters({ list, membershipEnabled }: { list: ReturnType<typeof useUrlListState>; membershipEnabled: boolean }) {
  return <div className="grid min-w-0 gap-3">
    <SegmentedControl label={t`Request state`} value={list.values.requestState}
      options={membershipEnabled ? applicationStates() : applicationStates().filter(option => STAFF_ONLY_STATES.includes(option.value))}
      onChange={(value) => list.update({ requestState: value, requestPage: "1", requestId: "" }, false)} />
    <div className="flex min-w-0 flex-wrap items-end gap-3">
      <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm text-muted">{t`Search applicants`}
        <SearchField className="desk-input w-full min-w-0" value={list.values.requestQ} placeholder={t`Name or email`}
          onChange={(event) => list.update({ requestQ: event.target.value, requestPage: "1", requestId: "" }, false)} /></label>
      <label className="grid gap-1 text-sm text-muted">{t`Request sort`}<select className="desk-input max-w-full" value={list.values.requestOrdering} onChange={(event) => list.update({ requestOrdering: event.target.value, requestPage: "1" }, false)}><option value="-created_at">{t`Newest`}</option><option value="created_at">{t`Oldest`}</option><option value="state">{t`State`}</option></select></label>
    </div>
    {list.values.requestId ? <LiveStatus className="flex flex-wrap items-center gap-2 text-sm text-muted">{t`Showing one application.`}
      <button type="button" className="desk-button" onClick={() => list.update({ requestId: "" }, false)}>{t`Show the whole queue`}</button></LiveStatus> : null}
  </div>;
}
