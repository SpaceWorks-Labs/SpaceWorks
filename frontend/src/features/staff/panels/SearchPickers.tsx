import { t } from "@lingui/core/macro";
import { useState } from "react";
import { AsyncSearchPicker } from "../AsyncSearchPicker";
import { useStaffGet } from "./shared";

/** UX-PRO-FIX-2 R3: containers and units are searched on the server (`q`) instead of loading up to
 * 1000 rows into a native select. Each picker holds one id and reads that row by id, so a choice
 * that is not on the current results page still shows its name. */
export type ContainerPick = { id: number; label: string; code?: string; location?: string; is_active?: boolean };
export type AssetPick = { id: number; asset_tag: string; serial_number?: string; status?: string };
type Page<T> = T[] | { count?: number; results: T[] };
const rowsOf = <T,>(data?: Page<T>) => Array.isArray(data) ? data : data?.results ?? [];

function single<T extends { id: number }>(rows: T[], next: { id: number }[], held?: T | null) {
  const id = next.length ? next[next.length - 1].id : null;
  return id === null ? null : rows.find(row => row.id === id) ?? (held?.id === id ? held : null);
}

/** One container by id, under the space's ["containers", id] prefix so every container invalidation reaches it. */
export function useContainerById<T extends ContainerPick = ContainerPick>(makerspaceId: number, id: string, enabled = true) {
  return useStaffGet<T>(["containers", makerspaceId, "detail", id], `/admin/containers/${encodeURIComponent(id)}`, enabled && Boolean(id));
}

export function ContainerSearchPicker({ makerspaceId, label, value, onChange, activeOnly = false, exclude, disabled = false, helper }: {
  makerspaceId: number; label: string; value: string; onChange: (id: string, container: ContainerPick | null) => void;
  activeOnly?: boolean; exclude?: (container: ContainerPick) => boolean; disabled?: boolean; helper?: string;
}) {
  const [term, setTerm] = useState("");
  const filters = [activeOnly ? "active=true" : "", term ? `q=${encodeURIComponent(term)}` : ""].filter(Boolean).join("&");
  const query = useStaffGet<Page<ContainerPick>>(["containers", makerspaceId, "search", filters],
    `/admin/makerspace/${makerspaceId}/containers${filters ? `?${filters}` : ""}`);
  const rows = rowsOf(query.data).filter(row => !exclude || !exclude(row));
  const [picked, setPicked] = useState<ContainerPick | null>(null);
  const known = picked && String(picked.id) === value ? picked : null;
  const fetched = useContainerById(makerspaceId, value, !known).data;
  const held = known ?? fetched;
  const option = (row: ContainerPick) => ({ id: row.id, label: row.label, detail: [row.code, row.location].filter(Boolean).join(" · ") || undefined });
  return <AsyncSearchPicker label={label} helper={helper} placeholder={t`Type a container name, code or place`}
    selected={held && String(held.id) === value ? [option(held)] : []} options={rows.map(option)} loading={query.isLoading}
    error={query.error instanceof Error ? query.error.message : null} emptyText={t`No matching container.`} disabled={disabled}
    onSearch={setTerm} onChange={next => { const row = single(rows, next, held); setPicked(row); onChange(row ? String(row.id) : "", row); }} />;
}

export function AssetSearchPicker({ productId, label, value, onChange, exclude, disabled = false }: {
  productId: number; label: string; value: string; onChange: (id: string, asset: AssetPick | null) => void;
  exclude?: (asset: AssetPick) => boolean; disabled?: boolean;
}) {
  const [term, setTerm] = useState("");
  const query = useStaffGet<Page<AssetPick>>(["inventory-assets", productId, "search", term],
    `/admin/inventory/${productId}/assets${term ? `?q=${encodeURIComponent(term)}` : ""}`, productId > 0);
  const rows = rowsOf(query.data).filter(row => !exclude || !exclude(row));
  const [picked, setPicked] = useState<AssetPick | null>(null);
  const known = picked && String(picked.id) === value ? picked : null;
  const fetched = useStaffGet<AssetPick>(["asset-detail", value], `/admin/assets/${encodeURIComponent(value)}`, !known && Boolean(value)).data;
  const held = known ?? fetched;
  const option = (row: AssetPick) => ({ id: row.id, label: row.asset_tag, detail: [row.serial_number, row.status].filter(Boolean).join(" · ") || undefined });
  return <AsyncSearchPicker label={label} placeholder={t`Type an asset tag or serial number`}
    selected={held && String(held.id) === value ? [option(held)] : []} options={rows.map(option)} loading={query.isLoading}
    error={query.error instanceof Error ? query.error.message : null} emptyText={t`No matching unit.`} disabled={disabled}
    onSearch={setTerm} onChange={next => { const row = single(rows, next, held); setPicked(row); onChange(row ? String(row.id) : "", row); }} />;
}
