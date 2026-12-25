import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ListLayout } from "../../../components/layouts";
import { ConfirmDialog, ListRow, StatusPill } from "../../../components/ui";
import { KIND_LABELS } from "./productDraft";
import type { ShopAccess } from "./shopAccess";
import { ShopProductForm } from "./ShopProductForm";
import { formatMoney } from "../../../lib/money";
import { archiveProduct, fetchSettings, listProducts, staffShopError, staffShopKeys, type ShopProduct } from "./staffShopApi";
import { isRetryable } from "../../../lib/api/errors";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";

const priceText = (product: ShopProduct, currency: string) => {
  const prices = (product.variants ?? []).filter(variant => !variant.archived_at).map(variant => Number(variant.price)).sort((a, b) => a - b);
  if (!prices.length) return t`No price`;
  const money = (value: number) => formatMoney(value, currency);
  return prices[0] === prices[prices.length - 1] ? money(prices[0]) : `${money(prices[0])} – ${money(prices[prices.length - 1])}`;
};

/** Products on sale (and archived ones), each opening its form. Archiving keeps history; nothing is deleted. */
export function ShopCatalogue({ makerspaceId, access }: { makerspaceId: number; access: ShopAccess }) {
  const client = useQueryClient();
  // DEEP-UX-4: "Running low" is a queue of its own; search narrows any tab by product name.
  const [view, setView] = useState<"live" | "low" | "archived">("live");
  const archived = view === "archived";
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const [page, setPage] = useState(1);
  const filters = { q, lowStock: view === "low" };
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [confirming, setConfirming] = useState<ShopProduct | null>(null);
  const query = useQuery({ queryKey: staffShopKeys.products(makerspaceId, archived, page, filters), queryFn: () => listProducts(makerspaceId, archived, page, filters),
    placeholderData: keepPreviousData, enabled: editing === null });
  const settings = useQuery({ queryKey: staffShopKeys.settings(makerspaceId), queryFn: () => fetchSettings(makerspaceId), retry: false });
  const archive = useMutation({ mutationFn: archiveProduct, onSettled: () => setConfirming(null),
    onSuccess: () => client.invalidateQueries({ queryKey: staffShopKeys.all(makerspaceId) }) });
  if (editing !== null) return <ShopProductForm makerspaceId={makerspaceId} productId={editing === "new" ? null : editing} access={access}
    onDone={() => setEditing(null)} />;
  const rows = query.data?.results ?? [];
  return <><ListLayout header={{ eyebrow: t`Shop`, title: t`Catalogue`, subtitle: t`What the shop sells, online and at the desk.`,
    primary: access.limited ? undefined : { label: t`New product`, icon: "Plus", onClick: () => setEditing("new") } }}
    tabs={[{ key: "live", label: t`On sale` }, { key: "low", label: t`Running low` }, { key: "archived", label: t`Archived` }]} activeTab={view}
    onTabChange={key => { setView(key as typeof view); setPage(1); }}
    filters={{ search: { label: t`Search products`, placeholder: t`Product name`, value: search, onChange: next => { setSearch(next); setPage(1); } } }}
    filtered={Boolean(search.trim())}
    filteredEmpty={{ message: t`No products match “${ph({ search: search.trim() })}”.`, action: { label: t`Clear search`, onClick: () => setSearch("") } }}
    callout={archive.error ? { size: "inline", tone: "danger", lead: staffShopError(archive.error) } : undefined}
    state={query.isPending ? { status: "loading" } : query.error ? { status: "error", error: staffShopError(query.error),
      onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
    isEmpty={!rows.length} empty={archived ? { message: t`No archived products.` } : view === "low" ? { message: t`Nothing is at or below its reorder point.` }
      : { message: t`No products yet. Add the first thing you sell.`, action: access.limited ? undefined : { label: t`New product`, onClick: () => setEditing("new") } }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: "rows", rows: rows.map(product => {
      const stock = (product.variants ?? []).filter(variant => variant.is_active && !variant.archived_at).reduce((sum, variant) => sum + (variant.available ?? 0), 0);
      return <ListRow key={product.id} title={product.name}
        identity={product.image_url ? { kind: "image", src: product.image_url } : { kind: "icon", icon: "Circle", tone: "neutral" }}
        meta={<span className="text-sm text-muted">{KIND_LABELS[product.kind ?? "other"]}{product.category ? ` · ${product.category}` : ""} · {priceText(product, settings.data?.currency ?? "")} · {t`${stock} available`}</span>}
        right={<span className="flex flex-wrap items-center gap-2">
          {!product.is_public ? <StatusPill label={t`Desk only`} tone="neutral" /> : null}
          {product.is_active === false && !archived ? <StatusPill label={t`Not on sale`} tone="warn" /> : null}
          {!archived ? <button type="button" className="desk-button-danger-outline min-h-11" disabled={archive.isPending}
            aria-label={t`Archive ${ph({ productName: product.name })}`} onClick={() => setConfirming(product)}>{t`Archive`}</button> : null}
        </span>}
        onClick={archived ? undefined : () => setEditing(product.id)} />;
    }) }} />
    <ConfirmDialog open={confirming !== null} tone="danger" title={confirming?.name ? t`Archive ${ph({ confirmingName: confirming.name })}?` : t`Archive this product?`} pending={archive.isPending}
      message={t`It leaves the shop and the till. Past orders, receipts and stock history keep it.`} confirmLabel={t`Archive product`}
      onCancel={() => setConfirming(null)} onConfirm={() => { if (confirming) archive.mutate(confirming.id); }} />
  </>;
}
