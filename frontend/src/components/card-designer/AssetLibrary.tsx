// The space's artwork library (decision 344(b)): every background, image and watermark the space uploaded, reusable
// in this design as a background or an image layer. Deleting gives the storage back and is refused while any design,
// saved version or template still uses the picture (the server checks; the message says so).
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import type { CardLibraryAsset } from "../../generated/api";
import { formatDateTime } from "../../lib/format";
import { staffRequest } from "../../lib/api";
import { ErrorBlock } from "../ui/ErrorBlock";
import { BoxSpinner } from "../BoxSpinner";
import { ErrorText } from "../ui/ErrorText";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import type { Background, Layer, Side } from "./cardTypes";
import { useAssetResult } from "./CardLayerView";
import { MAX_LAYERS, newLayer } from "./designDocument";
import { UploadButton } from "./BackgroundPicker";
import { usePagedList } from "./pagedList";

export type LibraryAsset = CardLibraryAsset;

function pictureLabel(asset: LibraryAsset, position: number) {
  const { width_px: width, height_px: height } = asset;
  const added = formatDateTime(asset.created_at, { dateStyle: "medium", timeStyle: "medium" });
  return t`Picture ${position}, ${width} × ${height} px, added ${added}`;
}

const libraryKey = (designId: number) => ["card-design-asset-library", designId] as const;

/** Every ready picture of the space, a page (24) at a time: "Show more" asks the server for the next page. */
export function useAssetLibrary(designId: number) {
  return usePagedList<LibraryAsset>(libraryKey(designId), `/admin/card-designs/${designId}/asset-library`,
    { enabled: designId > 0, staleTime: 30_000 });
}

function Thumb({ designId, asset }: { designId: number; asset: LibraryAsset }) {
  const { url, failed } = useAssetResult(designId, asset.asset_id);
  return <div className="grid aspect-[4/3] w-full place-items-center overflow-hidden rounded-control border border-line"
    style={{ background: /^#[0-9A-F]{6}$/i.test(asset.mean_colour) ? asset.mean_colour : undefined }}>
    {url ? <img src={url} alt="" className="h-full w-full object-cover" /> : failed
      ? <span className="m-1 rounded-control bg-panel px-2 py-1 text-center text-xs text-muted">{t`This picture could not be loaded.`}</span>
      : <BoxSpinner size={20} mono />}
  </div>;
}

export function AssetLibrary({ designId, side, stock, readOnly, onBackground, onAdd, onAssetColour }: {
  designId: number; side: Side; stock: string; readOnly: boolean; onBackground: (background: Background) => void;
  onAdd: (layer: Layer) => void; onAssetColour: (assetId: string, colour: string) => void;
}) {
  const client = useQueryClient();
  const library = useAssetLibrary(designId);
  const [message, setMessage] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<{ asset: LibraryAsset; label: string } | null>(null);
  const picture = deleting?.label ?? "";
  const remove = useMutation({
    mutationFn: (assetId: string) => staffRequest<void>(`/admin/card-designs/${designId}/asset-library/${assetId}`, { method: "DELETE" }),
    onSuccess: () => { setMessage(t`Picture deleted; its storage is free again.`); void client.invalidateQueries({ queryKey: libraryKey(designId) }); },
  });
  const full = side.layers.length >= MAX_LAYERS;
  const use = (asset: LibraryAsset, how: "background" | "layer") => {
    onAssetColour(asset.asset_id, asset.mean_colour);
    if (how === "background") onBackground({ kind: "image", asset_id: asset.asset_id, fit: "cover", dim_pct: 0, fallback: asset.mean_colour || "#FFFFFF" });
    else onAdd(newLayer("image", side, stock, { asset_id: asset.asset_id }));
  };
  return <div className="grid gap-3">
    <p className="text-xs text-muted">{t`Pictures uploaded in any design of this space. Use one here, or delete one nothing uses any more.`}</p>
    {readOnly ? null : <UploadButton designId={designId} kind="image" label={t`Upload a picture`}
      onUploaded={() => void client.invalidateQueries({ queryKey: libraryKey(designId) })} />}
    {library.isLoading ? <BoxSpinner size={24} mono /> : null}
    {library.isError ? <ErrorBlock error={library.error} onRetry={() => void library.refetch()} /> : null}
    {library.data && !library.rows.length ? <p className="text-sm text-muted">{t`No pictures yet.`}</p> : null}
    <ul className="grid grid-cols-2 gap-2">
      {library.rows.map((asset, index) => {
        const label = pictureLabel(asset, index + 1);
        return <li key={asset.asset_id} className="grid gap-1">
        <Thumb designId={designId} asset={asset} />
        <span className="text-[11px] text-muted">{t`${ph({ widthPx: asset.width_px })} × ${ph({ heightPx: asset.height_px })} px`}</span>
        {readOnly ? null : <div className="grid gap-1">
          <button type="button" className="desk-button-ghost min-h-11 text-xs" aria-label={t`Background: ${label}`} onClick={() => use(asset, "background")}>{t`Background`}</button>
          <button type="button" className="desk-button-ghost min-h-11 text-xs" disabled={full} aria-label={t`Add to card: ${label}`} onClick={() => use(asset, "layer")}>{t`Add to card`}</button>
          <button type="button" className="desk-button-ghost min-h-11 text-xs text-danger" disabled={remove.isPending}
            aria-label={t`Delete… ${label}`} onClick={() => setDeleting({ asset, label })}>
            {t`Delete…`}</button>
        </div>}
      </li>;
      })}
    </ul>
    {library.hasNextPage ? <button type="button" className="desk-button" disabled={library.isFetchingNextPage}
      onClick={() => void library.fetchNextPage()}>{t`Show more`}</button> : null}
    {remove.error ? <ErrorText message={remove.error.message} /> : null}
    <p role="status" className="text-sm text-muted empty:sr-only">{message}</p>
    {/* UX-PRO N6: an in-app confirm instead of window.confirm. */}
    <ConfirmDialog open={deleting !== null} tone="danger" title={t`Delete this picture?`}
      message={t`${picture} is removed from the space's library for every design. A picture still in use cannot be deleted.`}
      confirmLabel={t`Delete picture`} pending={remove.isPending} onCancel={() => setDeleting(null)}
      onConfirm={() => { if (deleting) { setMessage(null); remove.mutate(deleting.asset.asset_id, { onSettled: () => setDeleting(null) }); } }} />
  </div>;
}
