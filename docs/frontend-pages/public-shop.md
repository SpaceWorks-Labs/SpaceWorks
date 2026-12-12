# Shop, product and order link

## Route(s)

- `/shop`
- `/m/:slug/shop`
- `/shop/:productSlug`
- `/m/:slug/shop/:productSlug`
- `/shop/order/:token`
- `/m/:slug/shop/order/:token`

**Audience** Anonymous / buyer with order link. Catalogue and new sales depend on `shop`. The order status route uses its buyer token.

## What the page does

Browse products, select a product or variant and follow checkout when offered. An order link shows order state. Missing products and orders, empty results and request errors have their own views.

## What changed for 1.0.0 and why

- The public catalogue, checkout and orders were added for the per-space shop (L22). `1156385c6`
- Shop pages handle the module-off state explicitly so visitors cannot enter an unavailable purchase flow (FE-1). `330597803`

## Backend it talks to

Public endpoints under `/public/m/:slug/shop`, through `shopApi.ts`. Keys include `shopKeys.summary`, `shopKeys.products`, `shopKeys.product` and `shopKeys.status`.

## Source

- [frontend/src/features/shop/PublicShopPage.tsx](../../frontend/src/features/shop/PublicShopPage.tsx)
- [frontend/src/features/shop/PublicShopProductPage.tsx](../../frontend/src/features/shop/PublicShopProductPage.tsx)
- [frontend/src/features/shop/ShopOrderStatusPage.tsx](../../frontend/src/features/shop/ShopOrderStatusPage.tsx)
- [frontend/src/features/shop/shopApi.ts](../../frontend/src/features/shop/shopApi.ts)
