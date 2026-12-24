import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DetailLayout, ListLayout } from "../../../components/layouts";
import { ListRow, OverflowMenu, StatusPill } from "../../../components/ui";
import { featureEnabled } from "../../../lib/features";
import type { KitComponent } from "../../inventory/KitChecklist";
import { ContainerCreateModal } from "./ContainerCreateModal";
import { ContainerDetail } from "./ContainerDetail";
import { inventoryQueryState } from "./inventoryPresentation";
import { type Makerspace, useStaffGet } from "./shared";
import { useContainerById } from "./SearchPickers";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
export type Container = { id: number; code?: string; label: string; location?: string; is_active?: boolean; kit_components?: KitComponent[]; updated_at?: string; qr_code_id?: number | null };
const PAGE_SIZE = 24;
export function ContainersPanel({ makerspace, canEditInventory }: { makerspace: Makerspace; canEditInventory: boolean }) {
 const [params, setParams] = useSearchParams();
 const search = params.get("q") ?? "";
 const term = useDebouncedValue(search.trim());
 const status = params.get("view") ?? "all";
 const page = Math.max(1, Number(params.get("page")) || 1);
 // UX-PRO-FIX-2 R3: the server searches and pages (`q`, `active`, `page`) instead of loading up to 1000 rows.
 const query = [`page=${page}`, term ? `q=${encodeURIComponent(term)}` : "", status === "all" ? "" : `active=${status === "active"}`].filter(Boolean).join("&");
 const containers = useStaffGet<{ count: number; results: Container[] }>(["containers", makerspace.id, "list", query], `/admin/makerspace/${makerspace.id}/containers?${query}`);
 const leaving = useStepBackPage(containers, page, next => setPage(next, true));
 const rows = containers.data?.results ?? [];
 const count = containers.data?.count ?? rows.length;
 const setPage = (next: number, replace = false) => setParams(current => { if (next > 1) current.set("page", String(next)); else current.delete("page"); return current; }, { replace });
 const tabLabels: Record<string, string> = { all: t`All`, active: t`Active`, inactive: t`Inactive` };
 const found = useContainerById<Container>(makerspace.id, params.get("container") ?? "");
 const selected = found.data;
 const closeContainer = () => setParams(current => { current.delete("container"); current.delete("containerTab"); return current; });
 const href = (view: string) => { const next = new URLSearchParams(params); next.set("view", view); next.delete("page"); return `?${next}`; };
 const [createOpen, setCreateOpen] = useState(false);
 const create = { label: t`New container`, icon: "Plus" as const, onClick: () => setCreateOpen(true) };
 const openContainer = (id: number, tab?: string) => setParams(current => { current.set("container", String(id)); if (tab) current.set("containerTab", tab); else current.delete("containerTab"); return current; });
 return <ListLayout header={{ title: t`Containers`, subtitle: t`Boxes, bins and shelves with QR labels.`, primary: create }}
   state={leaving ? { status: "loading" } : inventoryQueryState(containers, "containers")} isEmpty={!rows.length} filtered={Boolean(term || status !== "all")}
   empty={{ message: t`No containers yet. Create a labelled box, bin or shelf.`, action: create }}
   filteredEmpty={{ message: t`Nothing matches these filters.`, action: { label: t`Clear filters`, onClick: () => setParams(current => { current.delete("q"); current.delete("view"); return current; }) } }}
   tabs={["all", "active", "inactive"].map(key => ({ key, label: tabLabels[key], href: href(key), count: key === status && containers.data ? count : undefined }))} activeTab={status}
   filters={{ search: { label: t`Search containers`, value: search, onChange: value => setParams(current => { current.set("q", value); current.delete("page"); return current; }, { replace: true }) } }}
   pagination={count > PAGE_SIZE ? { page, pageSize: PAGE_SIZE, count, onChange: setPage } : undefined}
   body={{ kind: "rows", rows: rows.map(container => <ListRow key={container.id} title={container.label} identity={{ kind: "code", code: container.code || String(container.id) }}
     meta={[container.code, container.location].filter(Boolean).join(" · ")} onClick={() => openContainer(container.id)}
     right={<div className="flex items-center gap-2"><StatusPill label={container.is_active === false ? t`Inactive` : t`Active`} tone={container.is_active === false ? "neutral" : "success"} />
       <OverflowMenu label={t`Actions for ${ph({ containerLabel: container.label })}`} actions={[{ label: t`Edit`, onClick: () => openContainer(container.id, "details") }, { label: t`Scan history`, onClick: () => openContainer(container.id, "history") }]} /></div>} />) }}
   detail={<><ContainerCreateModal makerspaceId={makerspace.id} open={createOpen} onClose={() => setCreateOpen(false)} onCreated={created => { setCreateOpen(false); openContainer(created.id, "details"); }} />
     {selected ? <ContainerDetail key={selected.id} container={selected} makerspaceId={makerspace.id} canEditInventory={canEditInventory} kitEnabled={featureEnabled(makerspace.enabled_features ?? [], "loans.kit_checklist")}
       warrantyEnabled={featureEnabled(makerspace.enabled_features ?? [], "inventory.warranty")}
     onClose={closeContainer} />
       : params.get("container") && found.error ? <DetailLayout presentation="drawer" open onClose={closeContainer} title={t`Container`} main={null}
         state={(found.error as { status?: number }).status === 404 ? { status: "ready" } : inventoryQueryState(found, "this container")} isEmpty
         empty={{ message: t`This container was not found. It may have been deleted.`, action: { label: t`All containers`, onClick: closeContainer } }} /> : null}</>} />;
}
