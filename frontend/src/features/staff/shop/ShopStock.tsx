import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { ListLayout } from "../../../components/layouts";
import { ListRow, StatusPill } from "../../../components/ui";
import type { ShopAccess } from "./shopAccess";
import { ShopMovements } from "./ShopMovements";
import { ShopStockDialog, type StockTarget } from "./ShopStockDialog";
import { listAllProducts, moveStock, staffShopError, staffShopKeys } from "./staffShopApi";
import { isRetryable } from "../../../lib/api/errors";

type Row = StockTarget & { held: number; available: number; reorder: number; sku: string };

/** Stock per variant: on hand, held for orders, available, and the reorder point. Managers restock and adjust. */
export function ShopStock({ makerspaceId, access }: { makerspaceId: number; access: ShopAccess }) {
  const client = useQueryClient();
  const [search, setSearch] = useState("");
  // SH2: only what needs reordering (sold out, or at/below its reorder point).
  const [lowOnly, setLowOnly] = useState(false);
  const [dialog, setDialog] = useState<{ target: StockTarget; mode: "restock" | "adjust" } | null>(null);
  const [history, setHistory] = useState<StockTarget | null>(null);
  const query = useQuery({ queryKey: staffShopKeys.allProducts(makerspaceId), queryFn: () => listAllProducts(makerspaceId) });
  const rows = useMemo<Row[]>(() => (query.data ?? []).flatMap(product => (product.variants ?? []).filter(variant => variant.id && !variant.archived_at)
    .map(variant => ({ variantId: variant.id as number, onHand: variant.on_hand, held: variant.held, available: variant.available,
      reorder: variant.reorder_point ?? 0, sku: variant.sku ?? "",
      label: (product.variants?.length ?? 0) > 1 ? `${product.name} · ${variant.name}` : product.name }))), [query.data]);
  const term = search.trim().toLowerCase();
  const isLow = (row: Row) => row.available <= 0 || (row.reorder > 0 && row.available <= row.reorder);
  const shown = (term ? rows.filter(row => row.label.toLowerCase().includes(term) || row.sku.toLowerCase().includes(term)) : rows)
    .filter(row => !lowOnly || isLow(row));
  const move = useMutation({ mutationFn: (args: Parameters<typeof moveStock>) => moveStock(...args),
    onSuccess: () => { setDialog(null); void client.invalidateQueries({ queryKey: staffShopKeys.all(makerspaceId) }); } });
  return <>
    <ListLayout header={{ eyebrow: t`Shop`, title: t`Stock`, subtitle: t`Held stock is set aside for orders that are not collected yet.` }}
      state={query.isPending ? { status: "loading" } : query.error ? { status: "error", error: staffShopError(query.error),
        onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined } : { status: "ready" }}
      filters={{ search: { label: t`Find an item`, placeholder: t`Name or SKU`, value: search, onChange: setSearch },
        views: <button type="button" className={lowOnly ? "desk-button-primary" : "desk-button"} aria-pressed={lowOnly} onClick={() => setLowOnly(value => !value)}>{t`Low stock only`}</button> }}
      filtered={Boolean(term || lowOnly)} isEmpty={!shown.length} empty={{ message: t`No products to stock yet.` }} filteredEmpty={{ message: t`No item matches.` }}
      body={{ kind: "rows", rows: shown.map(row => {
        const low = row.reorder > 0 && row.available <= row.reorder;
        return <ListRow key={row.variantId} title={row.label}
          meta={<span className="text-sm tabular-nums text-muted">{t`${ph({ sku: row.sku ? `${row.sku} · ` : "" })}${ph({ onHand: row.onHand })} on hand · ${ph({ held: row.held })} held · ${ph({ available: row.available })} available`}{row.reorder ? t` · reorder at ${ph({ reorder: row.reorder })}` : ""}</span>}
          right={<span className="flex flex-wrap items-center gap-2">
            {row.available <= 0 ? <StatusPill label={t`Sold out`} tone="danger" /> : low ? <StatusPill label={t`Low`} tone="warn" /> : null}
            <button type="button" className="desk-button min-h-11" aria-label={t`Stock history for ${ph({ label: row.label })}`} onClick={() => setHistory(row)}>{t`History`}</button>
            {access.manage ? <>
              <button type="button" className="desk-button min-h-11" aria-label={t`Restock ${ph({ label: row.label })}`} onClick={() => { move.reset(); setDialog({ target: row, mode: "restock" }); }}>{t`Restock`}</button>
              <button type="button" className="desk-button min-h-11" aria-label={t`Adjust ${ph({ label: row.label })}`} onClick={() => { move.reset(); setDialog({ target: row, mode: "adjust" }); }}>{t`Adjust`}</button>
            </> : null}
          </span>} />;
      }) }} />
    {dialog ? <ShopStockDialog target={dialog.target} mode={dialog.mode} pending={move.isPending} error={move.error} onClose={() => setDialog(null)}
      onSubmit={(body, key) => move.mutate([dialog.target.variantId, body, key])} /> : null}
    {history ? <ShopMovements makerspaceId={makerspaceId} variantId={history.variantId} label={history.label} onClose={() => setHistory(null)} /> : null}
  </>;
}
