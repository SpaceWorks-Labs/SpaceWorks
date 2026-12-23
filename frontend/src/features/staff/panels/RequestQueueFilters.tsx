import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { staffRequest } from "../../../lib/api";
import { requestStatusLabel } from "../../../components/ui/StatusStepper";
import { AsyncSearchPicker } from "../AsyncSearchPicker";
import { QUEUE_STATUSES } from "./requestQueueApi";
import type { RequestView } from "./requestTabs";

/** URL keys the queue filters live under; a tab click drops `status` and `due` (requestTabHref). */
export const REQUEST_FILTER_DEFAULTS = { status: "", due: "", item: "", itemName: "", from: "", to: "" };
type Values = Record<string, string>;
type Patch = (patch: Values) => void;

/** Removable chips for every filter that is set, so a narrowed queue never looks like the whole queue. */
export function requestFilterChips(tab: RequestView, values: Values, update: Patch) {
  const chips: { key: string; label: string; onRemove: () => void }[] = [];
  if (values.status && tab !== "all" && QUEUE_STATUSES[tab].includes(values.status)) chips.push({ key: "status", label: t`status ${ph({ requestStatusLabel: requestStatusLabel(values.status) })}`, onRemove: () => update({ status: "" }) });
  if (values.due && tab === "active") chips.push({ key: "due", label: values.due === "today" ? t`due today` : t`due soon`, onRemove: () => update({ due: "" }) });
  if (values.item) chips.push({ key: "item", label: t`item ${ph({ itemName: values.itemName || `#${values.item}` })}`, onRemove: () => update({ item: "", itemName: "" }) });
  if (values.from) chips.push({ key: "from", label: t`requested from ${ph({ from: values.from })}`, onRemove: () => update({ from: "" }) });
  if (values.to) chips.push({ key: "to", label: t`requested until ${ph({ to: values.to })}`, onRemove: () => update({ to: "" }) });
  return chips;
}

export function RequestQueueFilterControls({ makerspaceId, tab, values, update, canSearchItems }: {
  makerspaceId: number; tab: RequestView; values: Values; update: Patch;
  /** The item picker reads inventory, which needs `view_inventory`; without it the filter is omitted. */
  canSearchItems: boolean;
}) {
  const statuses = tab === "all" ? [] : QUEUE_STATUSES[tab];
  return <div className="grid min-w-64 gap-3">
    {statuses.length ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Status`}
      <select className="desk-input" value={statuses.includes(values.status) ? values.status : ""} onChange={event => update({ status: event.target.value })}>
        <option value="">{t`Any status`}</option>
        {statuses.map(status => <option key={status} value={status}>{requestStatusLabel(status)}</option>)}
      </select></label> : null}
    {tab === "active" ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Due back`}
      <select className="desk-input" value={values.due} onChange={event => update({ due: event.target.value })}>
        <option value="">{t`Any time`}</option><option value="today">{t`Due today`}</option><option value="soon">{t`Due in the next few days`}</option>
      </select></label> : null}
    {canSearchItems ? <ItemFilter makerspaceId={makerspaceId} values={values} update={update} /> : null}
    <fieldset className="grid gap-2"><legend className="text-sm font-semibold text-ink">{t`Requested between`}</legend>
      <div className="flex flex-wrap gap-2">
        <label className="grid gap-1 text-sm">{t`From`}<input type="date" className="desk-input" value={values.from} max={values.to || undefined} onChange={event => update({ from: event.target.value })} /></label>
        <label className="grid gap-1 text-sm">{t`Until`}<input type="date" className="desk-input" value={values.to} min={values.from || undefined} onChange={event => update({ to: event.target.value })} /></label>
      </div></fieldset>
  </div>;
}

type Product = { id: number; name: string; storage_location?: string };
function ItemFilter({ makerspaceId, values, update }: { makerspaceId: number; values: Values; update: Patch }) {
  const [term, setTerm] = useState("");
  const products = useQuery({ queryKey: ["request-item-filter", makerspaceId, term], enabled: term.length > 0, retry: false,
    queryFn: () => staffRequest<{ results: Product[] }>(`/admin/makerspace/${makerspaceId}/inventory?page=1&archived=false&ordering=name&q=${encodeURIComponent(term)}`) });
  const selected = values.item ? [{ id: Number(values.item), label: values.itemName || `#${values.item}` }] : [];
  return <AsyncSearchPicker label={t`Item`} placeholder={t`Search inventory`} selected={selected}
    options={(products.data?.results ?? []).map(row => ({ id: row.id, label: row.name, detail: row.storage_location || undefined }))}
    loading={products.isFetching} error={products.isError ? t`Couldn't search inventory. Try again.` : null} onSearch={setTerm}
    onChange={next => { const last = next.at(-1); update(last ? { item: String(last.id), itemName: last.label } : { item: "", itemName: "" }); }} />;
}
