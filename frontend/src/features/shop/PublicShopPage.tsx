import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { PublicLayout } from "../../components/layouts";
import { PageMetadata } from "../../components/PageMetadata";
import { Pagination, type QueryState } from "../../components/ui";
import { ShopCartDrawer } from "./ShopCartDrawer";
import { fetchProducts, fetchShop, shopErrorMessage, shopKeys, type ShopSummary } from "./shopApi";
import { ShopProductCard } from "./ShopProductCard";
import { useShopCart } from "./useShopCart";
import { publicShopOn } from "../inventory/PublicPageChrome";
import { useShopSpace } from "./useShopSpace";
import { isRetryable } from "../../lib/api/errors";
import { useUrlListState } from "../../lib/useUrlListState";
import { formatLocale } from "../../lib/format";
import { useStepBackPage } from "../../lib/useStepBackPage";

const PAGE_SIZE = 24;

/** `/m/:slug/shop`: the space's products for pickup, filtered by category, with a basket kept in this browser. */
export function PublicShopPage() {
  const space = useShopSpace();
  return <ShopCatalogue key={space.slug} space={space} />;
}

function ShopCatalogue({ space }: { space: ReturnType<typeof useShopSpace> }) {
  const cart = useShopCart(space.slug);
  const shopOff = space.bootstrap?.modules !== undefined && !publicShopOn(space.bootstrap);
  const selling = space.bootstrap?.charges_tracked?.shop !== false;
  const { values: { category }, page, setPage, replacePage, setFilter } = useUrlListState({ category: "", page: "1" });
  const [open, setOpen] = useState(false);
  const [categories, setCategories] = useState<string[]>([]);
  const shop = useQuery({ queryKey: shopKeys.summary(space.slug), queryFn: () => fetchShop(space.slug), enabled: !shopOff && Boolean(space.slug), retry: false });
  const products = useQuery({ queryKey: shopKeys.products(space.slug, page, category), enabled: !shopOff && Boolean(space.slug && shop.data),
    queryFn: () => fetchProducts(space.slug, page, category), placeholderData: keepPreviousData });
  useStepBackPage(products, page, replacePage);
  // The summary lists every category; a server without that list falls back to the unfiltered pages seen so far.
  const allCategories = (shop.data as (ShopSummary & { categories?: string[] }) | undefined)?.categories;
  useEffect(() => {
    if (category || !products.data) return;
    const seen = products.data.results.map(row => row.category).filter(Boolean);
    setCategories(current => [...new Set([...current, ...seen])]);
  }, [category, products.data]);
  if (shopOff) return <PublicLayout {...space.chrome} header={{ title: t`This shop is not available.` }} state={{ status: "ready" }}>{null}</PublicLayout>;
  const failed = !space.slug || shop.error || products.error;
  const state: QueryState = space.failure ?? (failed ? { status: "error", error: !space.slug ? t`This shop is not available.` : shopErrorMessage(shop.error ?? products.error),
    onRetry: [shop.error, products.error].filter(Boolean).some(isRetryable) ? () => { for (const query of [shop, products]) if (query.error && isRetryable(query.error)) void query.refetch(); } : undefined }
    : shop.isPending || products.isPending ? { status: "loading" } : { status: "ready" });
  const rows = products.data?.results ?? [];
  const currency = shop.data?.currency ?? "inr";
  const choose = (next: string) => setFilter("category", next);
  // In the reader's alphabet, so "apple" does not follow "Zines" as a code-unit sort puts it (line-web-04a-r2 F9).
  const chipNames = [...(allCategories ?? categories)].sort((a, b) => a.localeCompare(b, formatLocale()));
  return <div style={space.brandStyle}>
    <PageMetadata title={t`Shop · ${ph({ spaceName: space.name })}`} description={t`Things to buy from ${ph({ spaceName: space.name })}, for pickup at the space.`} path={space.path("shop")} />
    <PublicLayout {...space.chrome} state={state} isEmpty={!rows.length}
      empty={{ message: category ? t`Nothing in this category right now.` : t`Nothing is on sale right now. Check back soon.`,
        action: category ? { label: t`Show all products`, onClick: () => choose("") } : undefined }}
      breadcrumb={[{ label: space.name, href: space.path() }, { label: t`Shop` }]}
      header={{ title: t`Shop`, subtitle: t`Order online and collect at ${ph({ spaceName: space.name })}.`,
        primary: selling ? { label: cart.count ? t`Basket (${ph({ cartCount: cart.count })})` : t`Basket`, onClick: () => setOpen(true) } : undefined }}>
      <div className="grid gap-6">
        {chipNames.length ? <div role="group" aria-label={t`Filter by category`} className="flex flex-wrap gap-2">
          {["", ...chipNames].map(name => <button key={name || "all"} type="button" aria-pressed={category === name}
            className={`${category === name ? "desk-button-primary" : "desk-button"} min-h-11`} onClick={() => choose(name)}>{name || t`All`}</button>)}
        </div> : null}
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {rows.map(product => <ShopProductCard key={product.id} product={product} currency={currency}
            href={space.path(`shop/${product.slug}`)} selling={selling} onAdd={line => { cart.add(line); setOpen(true); }} />)}
        </ul>
        <Pagination page={page} totalPages={Math.ceil((products.data?.count ?? 0) / PAGE_SIZE)} count={products.data?.count}
          pageSize={PAGE_SIZE} onChange={setPage} disabled={products.isFetching} />
      </div>
    </PublicLayout>
    {selling && shop.data ? <ShopCartDrawer open={open} onClose={() => setOpen(false)} slug={space.slug} shop={shop.data} cart={cart} path={space.path} /> : null}
  </div>;
}
