import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorBlock, ErrorText, Modal } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError, isSurfaceOff } from "../../../lib/api/errors";
import { blockerText, inventoryRefusalText, refusalBlockers } from "./inventoryRefusals";
import { invalidateInventoryViews } from "../queryInvalidation";
import type { AdminProduct } from "./InventoryPanelShared";

/** Decision 1091: quantity <-> individual is an explicit, audited action (`convert-tracking`), never a field PATCH. */
export type ConversionBlocker = { code: string; detail: string; count: number };
export type ConversionPreview = { current: string; target: string; units_to_create: number; units_to_retire: number; blockers: ConversionBlocker[]; allowed: boolean };

export const conversionKey = (productId: number) => ["inventory-convert-tracking", productId] as const;

function modeLabel(mode: string) {
  return mode === "individual" ? t`individual units (one QR per unit)` : t`a count (one shared quantity)`;
}

export function TrackingConversionDialog({ product, makerspaceId, slug, open, onClose, onConverted }: {
  product: AdminProduct; makerspaceId: number; slug?: string; open: boolean; onClose: () => void; onConverted: (product: AdminProduct) => void;
}) {
  const queryClient = useQueryClient();
  const refresh = () => {
    invalidateInventoryViews(queryClient, makerspaceId, slug);
    for (const queryKey of [["inventory-assets", product.id], ["product-qr-history", product.id], ["dashboard", makerspaceId]]) queryClient.invalidateQueries({ queryKey });
  };
  const preview = useQuery({ queryKey: conversionKey(product.id), enabled: open, staleTime: 0,
    queryFn: () => staffRequest<ConversionPreview>(`/admin/inventory/${product.id}/convert-tracking`) });
  const convert = useMutation({
    mutationFn: (target: string) => staffRequest<AdminProduct>(`/admin/inventory/${product.id}/convert-tracking`, { method: "POST", body: JSON.stringify({ target }) }),
    onSuccess: converted => {
      refresh();
      queryClient.removeQueries({ queryKey: conversionKey(product.id) });
      onConverted(converted);
    },
    // INV-FLOWS contract: a race re-reads the blockers; `already_target_mode` means this view is stale.
    onError: error => {
      if (refusalBlockers(error).length) void preview.refetch();
      if (error instanceof StructuredApiError && error.code === "already_target_mode") refresh();
    },
  });
  const data = preview.data;
  const raced = refusalBlockers(convert.error);
  const blockers = raced.length ? raced : data?.blockers ?? [];
  const blocked = blockers.length > 0;
  const close = () => { if (!convert.isPending) { convert.reset(); onClose(); } };
  const confirmLabel = data?.target === "individual" ? t`Convert to individual units` : t`Convert to a count`;
  return <Modal open={open} onClose={close} busy={convert.isPending} title={t`Change how ${ph({ productName: product.name })} is tracked`}
    footer={<div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button type="button" className="desk-button w-full sm:w-auto" disabled={convert.isPending} onClick={close}>{t`Cancel`}</button>
      {data ? <button type="button" className="desk-button-danger w-full sm:w-auto" disabled={convert.isPending || blocked}
        aria-describedby={blocked ? "conversion-blocked" : undefined} onClick={() => convert.mutate(data.target)}>{convert.isPending ? t`Converting…` : confirmLabel}</button> : null}
    </div>}>
    {preview.isLoading ? <LogoLoader label={t`Checking what this change would do…`} size={48} className="min-h-24 py-3" /> : null}
    {isSurfaceOff(preview.error) || (preview.error instanceof StructuredApiError && preview.error.status === 403) ? <ErrorText message={inventoryRefusalText(preview.error)} />
      : preview.error ? <ErrorBlock error={preview.error} resource={t`the conversion check`} onRetry={() => { void preview.refetch(); }} /> : null}
    {data ? <div className="grid gap-4 text-sm">
      <p className="text-ink">{t`From ${ph({ modeLabel: modeLabel(data.current) })} to ${ph({ target: modeLabel(data.target) })}.`}</p>
      <ul className="grid gap-1 text-ink" aria-label={t`What will change`}>
        {data.target === "individual" ? <li>{plural(ph({ unitsToCreate: data.units_to_create }), { one: "# unit will be created, each ready for its own QR label.", other: "# units will be created, each ready for its own QR label." })}</li> : null}
        {data.target === "quantity" ? <li>{plural(ph({ unitsToRetire: data.units_to_retire }), { one: "# unit will be retired and its QR code revoked; the count becomes #.", other: "# units will be retired and their QR codes revoked; the count becomes #." })}</li> : null}
        <li>{t`Loan history, scans and evidence stay attached to the item, and the change is recorded in the audit log.`}</li>
      </ul>
      {blocked ? <div id="conversion-blocked" role="alert" className="grid gap-2 rounded-control border border-danger-line bg-panel p-3 text-danger">
        <p className="font-semibold">{t`This can't be converted yet. Resolve these first:`}</p>
        <ul className="list-disc pl-5">{blockers.map(blocker => <li key={blocker.code}>{blockerText(blocker)}</li>)}</ul>
      </div> : <p className="rounded-control border border-danger-line bg-panel p-3 text-danger">{data.target === "quantity"
        ? t`This can't be undone: retired units and revoked QR codes are permanent, and the labels can't be reused. Converting back later creates new units and new labels.`
        : t`This can't be undone as it stands: converting back later retires these units and revokes their QR codes permanently.`}</p>}
      {convert.error && !raced.length ? <ErrorText message={inventoryRefusalText(convert.error)} /> : null}
    </div> : null}
  </Modal>;
}
