import { ItemEligibility } from "../eligibility/ItemEligibility";
import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FormPageLayout } from "../../../components/layouts";
import { ConfirmDialog, type QueryState } from "../../../components/ui";
import { ImageUploader } from "../ImageUploader";
import { draftFromForm, formFromProduct, formProblem, keepTypedProduct, type ProductForm } from "./productDraft";
import type { ShopAccess } from "./shopAccess";
import { ShopBundleParts } from "./ShopBundleParts";
import { ShopProductFields } from "./ShopProductFields";
import { ShopVariantsEditor, type VariantRow } from "./ShopVariantsEditor";
import {
  archiveVariant, createProduct, fetchProduct, fetchSettings, listAllProducts, productImageEndpoint, staffShopError, staffShopKeys, updateProduct,
  type ProductDraft, type ShopProduct,
} from "./staffShopApi";
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Create or edit one product: its fields, variants and options, kit parts and photo. */
export function ShopProductForm({ makerspaceId, productId, access, onDone }: {
  makerspaceId: number; productId: number | null; access: ShopAccess; onDone: () => void;
}) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: staffShopKeys.product(makerspaceId, productId ?? 0), queryFn: () => fetchProduct(productId!),
    enabled: productId !== null });
  const settings = useQuery({ queryKey: staffShopKeys.settings(makerspaceId), queryFn: () => fetchSettings(makerspaceId), retry: false });
  const needsProduct = productId !== null && !query.data;
  const pending = needsProduct ? query : settings;
  const state: QueryState = pending.error ? { status: "error", error: staffShopError(pending.error),
    onRetry: isRetryable(pending.error) ? () => { void pending.refetch(); } : undefined }
    : { status: pending.data ? "ready" : "loading" };
  return needsProduct || !settings.data
    ? <FormPageLayout header={{ title: t`Product` }} back={{ label: t`Catalogue`, onClick: onDone }} form={null}
      submit={{ label: t`Save`, disabled: true, disabledReason: t`Loading the product.` }}
      state={state} />
    : <ProductEditor key={productId ?? "new"} makerspaceId={makerspaceId} product={query.data} access={access} onDone={onDone}
      currency={settings.data.currency} state={state}
      onSaved={saved => { client.setQueryData(staffShopKeys.product(makerspaceId, saved.id), saved); void client.invalidateQueries({ queryKey: staffShopKeys.all(makerspaceId) }); }} />;
}

function ProductEditor({ makerspaceId, product, access, onDone, onSaved, currency, state }: {
  makerspaceId: number; product?: ShopProduct; access: ShopAccess; onDone: () => void; onSaved: (product: ShopProduct) => void;
  currency?: string; state: QueryState;
}) {
  const [form, setForm] = useState<ProductForm>(() => formFromProduct(product, currency));
  const [archiving, setArchiving] = useState<VariantRow | null>(null);
  const [tried, setTried] = useState(false);
  // Any edit ends the last save's result, so "Saved." never sits above unsaved changes.
  const patch = (next: Partial<ProductForm>) => { setForm(current => ({ ...current, ...next })); if (!save.isPending) save.reset(); };
  const parts = useQuery({ queryKey: staffShopKeys.allProducts(makerspaceId), queryFn: () => listAllProducts(makerspaceId), enabled: access.features.bundles });
  const choices = (parts.data ?? []).filter(row => row.id !== product?.id).flatMap(row => (row.variants ?? [])
    .filter(variant => variant.id && !variant.archived_at).map(variant => ({ id: variant.id as number,
      label: (row.variants?.length ?? 0) > 1 ? `${row.name} · ${variant.name}` : row.name })));
  const save = useMutation({
    mutationFn: (sent: ProductForm) => {
      const draft = draftFromForm(sent, access);
      return product ? updateProduct(product.id, draft) : createProduct(makerspaceId, draft as ProductDraft);
    },
    // New variants come back with ids; reload the form so a second save updates them instead of adding copies.
    onSuccess: (saved, sent) => {
      onSaved(saved);
      if (product) setForm(current => keepTypedProduct(current, sent, formFromProduct(saved, currency))); else onDone();
    },
  });
  const archive = useMutation({ mutationFn: (row: VariantRow) => archiveVariant(row.id!), onSuccess: (_, row) => {
    patch({ variants: form.variants.filter(variant => variant.key !== row.key) }); setArchiving(null);
  } });
  const problem = formProblem(form, currency);
  const content = (value: ProductForm) => JSON.stringify(draftFromForm(value, access));
  const saved = save.isSuccess && Boolean(product) && content(form) === content(formFromProduct(product, currency));
  return <>
    <FormPageLayout state={state} back={{ label: t`Catalogue`, onClick: onDone }}
      header={{ eyebrow: t`Shop`, title: product ? product.name : t`New product`, subtitle: product ? undefined : t`You can add a photo after the first save.` }}
      submit={{ label: product ? t`Save changes` : t`Create product`, pending: save.isPending, pendingLabel: t`Saving…`,
        onClick: () => { setTried(true); if (!problem && state.status === "ready") save.mutate(form); } }}
      cancel={{ label: t`Cancel`, onClick: onDone }}
      form={<div className="grid grid-cols-1 gap-8 [&>*]:min-w-0 [&_.desk-input]:min-w-0 [&_.desk-input]:max-w-full">
        {tried && problem ? <p role="alert" className="text-sm text-danger">{problem}</p> : null}
        {save.error ? <p role="alert" className="text-sm text-danger">{staffShopError(save.error)}</p> : null}
        {saved ? <LiveStatus className="text-sm text-muted">{t`Saved.`}</LiveStatus> : null}
        <ShopProductFields form={form} onChange={patch} access={access} />
        {product ? <ItemEligibility makerspaceId={makerspaceId} area="shop" itemKey={`product:${product.id}`} /> : null}
        {product ? <ImageUploader endpoint={productImageEndpoint(product.id)} currentUrl={product.image_url || null} label={t`Product photo`}
          onChanged={() => { void fetchProductAgain(); }} /> : null}
        <p className="text-sm text-muted">{t`Variants share the product photo. Stock is changed in the Stock section.`}</p>
        <ShopVariantsEditor rows={form.variants} onChange={variants => patch({ variants })} linkConsumables={access.features.consumableLink}
          showReorder={access.features.reorder} pricesLocked={access.limited} onArchive={row => row.id !== undefined ? setArchiving(row) : patch({ variants: form.variants.filter(v => v.key !== row.key) })} />
        {access.features.bundles ? <ShopBundleParts parts={form.parts} choices={choices} bundleMode={form.bundle_mode}
          onBundleMode={bundle_mode => patch({ bundle_mode })} onChange={next => patch({ parts: next })} /> : null}
        {archive.error ? <p role="alert" className="text-sm text-danger">{staffShopError(archive.error)}</p> : null}
      </div>} />
    <ConfirmDialog open={archiving !== null} title={t`Archive this variant?`} tone="danger" pending={archive.isPending}
      message={t`It leaves the shop and the till. Past orders and stock history keep it.`} confirmLabel={t`Archive variant`}
      onCancel={() => setArchiving(null)} onConfirm={() => { if (archiving) archive.mutate(archiving); }} />
  </>;

  async function fetchProductAgain() {
    if (product) onSaved(await fetchProduct(product.id));
  }
}
