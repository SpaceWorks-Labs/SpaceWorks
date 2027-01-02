# shop

The public shop, product pages, cart and checkout, and a buyer's own orders.

## Screens

Main components: `PublicShopPage`, `PublicShopProductPage`, `ShopOrderStatusPage`, `GuestIdentityFields`,
`ShopBuyerOrderView`, `ShopCartDrawer`, `ShopCartLines`, `ShopCheckout`, `ShopGuestPayOnline`, `ShopOrderHistory`,
`ShopOrderPlaced`, `ShopPolicyNotes`, `ShopProductCard`, `ShopQuoteSummary`. 1 smaller components sit beside them.

## Routes

- `/shop`: `PublicShopPage`
- `/shop/:productSlug`: `PublicShopProductPage`
- `/shop/order/:token`: `ShopOrderStatusPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `eventOffersApi.ts`, `shopApi.ts`.
- Shared helpers: `tenantPublicRequest`, `memberRequest`, `tenantMemberRequest`, `isSurfaceOff`, `getAccessToken`,
`refreshAccessToken`.
- `queryKey` roots: `shop`.

## Who can see it

Public while the `shop` module is on; order history needs the buyer. The staff side is in `staff`.
