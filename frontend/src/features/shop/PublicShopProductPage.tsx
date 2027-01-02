import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";

import { PublicDetailLayout, PublicLayout } from "../../components/layouts";
import { PageMetadata } from "../../components/PageMetadata";
import type { QueryState, StatusPillProps } from "../../components/ui";
import { ShopCartDrawer } from "./ShopCartDrawer";
import { fetchProduct, fetchShop, priceRange, shopErrorMessage, shopKeys, shopMoney, stockLabel, variantLabel } from "./shopApi";
import { ShopVariantPicker, typedShopQuantity } from "./ShopVariantPicker";
import { useShopCart } from "./useShopCart";
import { publicShopOn } from "../inventory/PublicPageChrome";
import { useShopSpace } from "./useShopSpace";
import { isRetryable } from "../../lib/api/errors";

/** `/m/:slug/shop/:productSlug`: one product, its options and stock, and "Add to basket". */
export function PublicShopProductPage() {
  const { productSlug = "" } = useParams();
  const space = useShopSpace();
  return <ProductDetails key={space.slug} space={space} productSlug={productSlug} />;
}

function ProductDetails({ space, productSlug }: { space: ReturnType<typeof useShopSpace>; productSlug: string }) {
  const cart = useShopCart(space.slug);
  const shopOff = space.bootstrap?.modules !== undefined && !publicShopOn(space.bootstrap);
  const selling = space.bootstrap?.charges_tracked?.shop !== false;
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<number | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [selectedProductSlug, setSelectedProductSlug] = useState(productSlug);
  if (selectedProductSlug !== productSlug) {
    setSelectedProductSlug(productSlug);
    setChosen(null);
    setQuantity("1");
    setOpen(false);
  }
  const shop = useQuery({ queryKey: shopKeys.summary(space.slug), queryFn: () => fetchShop(space.slug), enabled: !shopOff && Boolean(space.slug), retry: false });
  const query = useQuery({ queryKey: shopKeys.product(space.slug, productSlug), queryFn: () => fetchProduct(space.slug, productSlug),
    enabled: !shopOff && Boolean(space.slug && productSlug), retry: false });
  if (shopOff) return <PublicLayout {...space.chrome} header={{ title: t`This shop is not available.` }} state={{ status: "ready" }}>{null}</PublicLayout>;
  const product = query.data;
  const currency = shop.data?.currency ?? "inr";
  const unit = product?.unit ?? "";
  const firstOpen = product?.variants.find(variant => !variant.sold_out);
  const variant = product?.variants.find(row => row.id === (chosen ?? firstOpen?.id)) ?? null;
  const price = variant?.price;
  const error = !space.slug ? new Error(t`This shop is not available.`) : shop.error ?? query.error;
  const state: QueryState = space.failure ?? (error ? { status: "error", error: shopErrorMessage(error) || t`This item is not available.`,
    onRetry: [shop.error, query.error].filter(Boolean).some(isRetryable) ? () => { void shop.refetch(); void query.refetch(); } : undefined }
    : shop.isLoading || query.isLoading ? { status: "loading" } : { status: "ready" });
  const stock = variant ? stockLabel(variant) : product?.sold_out ? { label: t`Sold out`, tone: "danger" as const } : null;
  const chips: StatusPillProps[] = [...(stock ? [stock] : []), ...(product?.members_only ? [{ label: t`Members only`, tone: "info" as const }] : [])];
  const count = typedShopQuantity(quantity);
  const add = () => {
    if (!selling || !product || !variant || price == null || count === null) return;
    cart.add({ variantId: variant.id, label: variantLabel(product, variant), price: String(price), productSlug: product.slug,
      max: product.max_per_order }, count);
    setOpen(true);
  };
  return <div style={space.brandStyle}>
    {product ? <PageMetadata title={`${product.name} · ${space.name}`} description={product.description || product.name}
      image={product.image_url || undefined} path={space.path(`shop/${product.slug}`)} /> : null}
    <PublicLayout {...space.chrome} state={state}
      breadcrumb={[{ label: t`Shop`, href: space.path("shop") }, { label: product?.name ?? t`Item` }]}>
      <PublicDetailLayout title={product?.name ?? (state.status === "error" ? t`Item unavailable` : t`Item`)} state={state}
        cover={product?.image_url ? { src: product.image_url, alt: "" } : undefined} chips={chips}
        tagline={selling && product ? priceRange(product, currency) : undefined}
        sections={product ? [
          { id: "about", label: t`About this item`, content: <p className="whitespace-pre-wrap leading-7">{product.description || t`No description yet.`}</p> },
          ...(selling ? [{ id: "pickup", label: t`Pickup`, content: <p className="leading-7">{t`Order online, then collect it at ${ph({ spaceName: space.name })}`}{shop.data?.pay_online ? "." : t` and pay at the desk.`}</p> }] : []),
        ] : []}
        actionCard={{ title: selling ? t`Buy` : t`Shop`, state: !selling || product?.sold_out ? "closed" : "open",
          note: !selling ? t`This shop is not taking orders right now.` : product?.sold_out ? t`This item is sold out.` : undefined,
          summary: selling && price != null ? <p className="text-2xl font-semibold tabular-nums">{shopMoney(price, currency)}
            {product?.unit ? <span className="ml-1 text-sm font-normal text-muted">{t`per ${unit}`}</span> : null}</p> : null,
          form: selling && product ? <ShopVariantPicker product={product} currency={currency} variantId={variant?.id ?? null} quantity={quantity}
            onVariant={setChosen} onQuantity={setQuantity} /> : null,
          primary: selling ? { label: t`Add to basket`, onClick: add, disabled: !variant || variant.sold_out || price == null || count === null,
            disabledReason: !variant || variant.sold_out || price == null ? t`Choose an option that is in stock.` : count === null ? t`Enter a quantity of 1 or more.` : undefined } : undefined,
          secondary: selling && cart.count ? [{ label: t`View basket (${ph({ cartCount: cart.count })})`, onClick: () => setOpen(true) }] : undefined,
          mobileBar: { summary: product?.name ?? t`Item`, label: selling ? t`Buy` : t`View item` } }} />
    </PublicLayout>
    {selling && shop.data ? <ShopCartDrawer open={open} onClose={() => setOpen(false)} slug={space.slug} shop={shop.data} cart={cart} path={space.path} /> : null}
  </div>;
}
