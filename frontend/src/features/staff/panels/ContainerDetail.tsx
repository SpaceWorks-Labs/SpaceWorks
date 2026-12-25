import { ph, t } from "@lingui/core/macro";
import { EmptyState } from "../../../components/ui/EmptyState";
import { InventoryDetailNavigation } from "./InventoryDetailNavigation";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { DetailLayout } from "../../../components/layouts";
import { ErrorText, OverflowMenu, RelativeTime, SettingsActions, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { isVersionConflict } from "../../../lib/api/errors";
import { WarrantySection } from "../WarrantySection";
import { ShowOnShelf } from "../shelf/ShowOnShelf";
import { invalidateContainerViews } from "../queryInvalidation";
import { useStaffGet } from "./shared";
import { assetStatusLabel } from "./InventoryPanelShared";
import { QrImage } from "./QrImage";
import { ContainerQrLabel } from "./ContainerQrLabel";
import { KitDefinitionEditor } from "../../inventory/KitChecklist";
import { inventoryQueryState } from "./inventoryPresentation";
import { inventoryRefusalText } from "./inventoryRefusals";
import type { Container } from "./ContainersPanel";
import { LogoLoader } from "../../../components/LogoLoader";
type Contents = {
  products: { id: number; name: string; available_quantity: number; tracking_mode: string }[];
  assets: { id: number; asset_tag: string; product: string; status: string }[];
  children: Container[];
};
type History = { scans: { id: string; source: string; context: string; actor: number | null; created_at: string }[] };

export function ContainerDetail({ container, makerspaceId, canEditInventory, kitEnabled, warrantyEnabled = true, onClose }: { container: Container; makerspaceId: number; canEditInventory: boolean; kitEnabled: boolean; warrantyEnabled?: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [params] = useSearchParams();
  const panel = params.get("containerTab") ?? "contents";
  const [snapshot, setSnapshot] = useState(container);
  const [label, setLabel] = useState(container.label);
  const [location, setLocation] = useState(container.location ?? "");
  const [isActive, setIsActive] = useState(container.is_active ?? true);
  const [components, setComponents] = useState(container.kit_components ?? []);
  const changes = {
    ...(label.trim() !== snapshot.label.trim() ? { label: label.trim() } : {}),
    ...(location.trim() !== (snapshot.location ?? "").trim() ? { location: location.trim() } : {}),
    ...(isActive !== (snapshot.is_active ?? true) ? { is_active: isActive } : {}),
    ...(kitEnabled && JSON.stringify(components) !== JSON.stringify(snapshot.kit_components ?? []) ? { kit_components: components } : {}),
  };
  const resetDraft = (latest: Container) => {
    setSnapshot(latest);
    setLabel(latest.label);
    setLocation(latest.location ?? "");
    setIsActive(latest.is_active ?? true);
    setComponents(latest.kit_components ?? []);
  };

  const contents = useStaffGet<Contents>(["container-contents", container.id], `/admin/containers/${container.id}/contents`, panel === "contents");
  const empty = Boolean(contents.data) && !contents.data!.products.length && !contents.data!.assets.length && !contents.data!.children.length;
  const history = useStaffGet<History>(["container-history", container.id], `/admin/containers/${container.id}/history`, panel === "history");

  const save = useMutation({
    mutationFn: () =>
      staffRequest<Container>(`/admin/containers/${container.id}/move`, {
        method: "POST",
        body: JSON.stringify({ ...changes, expected_updated_at: snapshot.updated_at }),
      }),
    onMutate: () => ({ label, location, isActive, components }),
    onSuccess: (updated, _sent, sent) => {
      // Text typed while the save ran stays; the rest takes the server's answer (screens-04 L3).
      setSnapshot(updated);
      setLabel(now => now === sent.label ? updated.label : now);
      setLocation(now => now === sent.location ? updated.location ?? "" : now);
      setIsActive(now => now === sent.isActive ? updated.is_active ?? true : now);
      setComponents(now => now === sent.components ? updated.kit_components ?? [] : now);
      invalidateContainerViews(queryClient, makerspaceId, container.id);
    },
    onError: error => isVersionConflict(error)
      ? queryClient.invalidateQueries({ queryKey: ["containers", makerspaceId] }) : undefined,
  });
  const href = (key: string) => { const next = new URLSearchParams(params); next.set("containerTab", key); return `?${next}`; };
  const query = panel === "contents" ? contents : panel === "history" ? history : null;
  return <InventoryDetailNavigation><DetailLayout leaveGuard={Object.keys(changes).length ? t`Your unsaved changes will be lost.` : undefined} presentation="drawer" open onClose={onClose} title={container.label} identity={{ kind: "code", code: container.code || String(container.id) }} meta={[container.code ?? "", container.location ?? ""]}
    status={<StatusPill label={container.is_active === false ? t`Inactive` : t`Active`} tone={container.is_active === false ? "neutral" : "success"} />}
    state={query ? inventoryQueryState(query, panel === "history" ? "scan history" : "container contents") : { status: "ready" }}
    tabs={["contents", "history", "details"].map(key => ({ key, label: ({ contents: t`Contents`, history: t`History`, details: t`Details` } as Record<string, string>)[key], href: href(key) }))} activeTab={panel}
    main={<div className="grid gap-4">
      <ShowOnShelf makerspaceId={makerspaceId} targetType="box" targetId={container.id} name={container.label} />
      <ContainerQrLabel container={container} makerspaceId={makerspaceId} />
      {panel === "details" ? (
        <div className="mt-3 grid gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto_auto] md:items-end">
          <label className="eyebrow grid min-w-0 gap-1"><span>{t`Label`}</span><input className="desk-input min-w-0" value={label} onChange={(event) => setLabel(event.target.value)} /></label>
          <label className="eyebrow grid min-w-0 gap-1"><span>{t`Location`}</span><input className="desk-input min-w-0" value={location} onChange={(event) => setLocation(event.target.value)} /></label>
          <label className="eyebrow flex items-center gap-2"><input type="checkbox" checked={isActive} onChange={(event) => setIsActive(event.target.checked)} /> {t` Active`}</label>
          
        </div>
      ) : null}
      <ErrorText message={inventoryRefusalText(save.error)} />
      {panel === "details" && kitEnabled ? <KitDefinitionEditor value={components} onChange={setComponents} /> : null}
      {panel === "details" && Object.keys(changes).length > 0 ? <SettingsActions pending={save.isPending} disabled={!label.trim() || isVersionConflict(save.error)} onSave={() => save.mutate()} onDiscard={() => { resetDraft(container); save.reset(); }} /> : null}
      {panel === "contents" ? (
        <div className="mt-3 grid gap-2 rounded-md border border-line bg-bg p-2">
          {contents.isLoading ? <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" /> : null}
          {contents.error instanceof Error ? <p className="text-xs text-danger">{contents.error.message}</p> : null}
          {empty ? <p className="text-xs text-muted">{t`This container is empty.`}</p> : null}
          {contents.data && !empty ? <><h4 className="title-section">{t`Products`}</h4>
          {contents.data.products.length ? contents.data.products.map((product) => (
            <p key={product.id} className="text-xs text-muted">{t`${ph({ productName: product.name })} - ${ph({ availableQuantity: product.available_quantity })} available`}</p>
          )) : <p className="text-xs text-muted">{t`No products here.`}</p>}
          <h4 className="title-section mt-1">{t`Asset units`}</h4>
          {contents.data.assets.length ? contents.data.assets.map((asset) => (
            <AssetQrRow key={asset.id} asset={asset} canEditInventory={canEditInventory} warrantyEnabled={warrantyEnabled} />
          )) : <p className="text-xs text-muted">{t`No single units here.`}</p>}</> : null}
          {contents.data?.children.length ? (
            <p className="mt-1 text-xs text-muted">{t`Sub-containers: ${ph({ children: contents.data.children.map((child) => child.label).join(", ") })}`}</p>
          ) : null}
        </div>
      ) : null}

      {panel === "history" ? (
        <div className="mt-3 rounded-md border border-line bg-bg p-2">
          {history.isLoading ? <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" /> : null}
          {history.error instanceof Error ? <p className="text-xs text-danger">{history.error.message}</p> : null}
          {!history.isLoading && !history.error && history.data?.scans.length ? history.data.scans.map((scan) => (
            <p key={scan.id} className="tabular-nums text-xs text-muted"><RelativeTime date={scan.created_at} exact /> · {scan.context || t`Scan`} · {scan.source === "box_scan" ? t`reviewed handover` : t`QR scan`}</p>
          )) : !history.isLoading && !history.error ? <EmptyState message={t`No scans yet.`} /> : null}
        </div>
      ) : null}
    </div>} /></InventoryDetailNavigation>;
}

// Reprint a single unit's QR without rebuilding a whole batch: POST asset/<id>/qr is a
// get_or_create, so it returns the existing active QR (or makes one) and we render it.
function AssetQrRow({ asset, canEditInventory, warrantyEnabled }: { asset: { id: number; asset_tag: string; product: string; status: string }; canEditInventory: boolean; warrantyEnabled: boolean }) {
  const [qrId, setQrId] = useState<number | null>(null);
  const [showWarranty, setShowWarranty] = useState(false);
  const show = useMutation({
    mutationFn: () => staffRequest<{ id: number }>(`/admin/assets/${asset.id}/qr`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (qr) => setQrId(qr.id),
  });
  return (
    <div className="min-w-0 rounded-md border border-line bg-surface p-2">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span className="min-w-0 [overflow-wrap:anywhere]">{asset.asset_tag}</span><StatusPill label={assetStatusLabel(asset.status)} />
        <button type="button" className="desk-button-ghost" disabled={show.isPending} onClick={() => show.mutate()}>{qrId ? t`QR shown` : t`Show QR`}</button>
        {warrantyEnabled ? <OverflowMenu label={t`Actions for ${ph({ assetTag: asset.asset_tag })}`} actions={[{ label: showWarranty ? t`Hide warranty` : t`Warranty`, onClick: () => setShowWarranty(value => !value) }]} /> : null}
        {qrId ? <div className="basis-full"><div className="w-40 max-w-full"><QrImage qrId={qrId} label={asset.asset_tag} /></div></div> : null}
        {show.error instanceof Error ? <span className="text-danger">{show.error.message}</span> : null}
      </div>
      {showWarranty && warrantyEnabled ? <div className="mt-2"><WarrantySection key={asset.id} hostKind="asset" hostId={asset.id} disabled={!canEditInventory} /></div> : null}
    </div>
  );
}
