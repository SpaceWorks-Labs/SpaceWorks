# My shop orders and order detail

## Route(s)

- `/member/shop-orders`
- `/member/shop-orders/:orderId`
- `/m/:slug/member/shop-orders`
- `/m/:slug/member/shop-orders/:orderId`

**Audience** Signed-in buyer. The page checks the `shop` module and uses the purchaser’s session.

## What the page does

List your purchases, open an order and cancel when allowed. Order detail and list views show loading, empty or unavailable feedback.

## What changed for 1.0.0 and why

- The shop rollout added an order history so buyers can revisit purchases (L22). `1156385c6`
- The member page shows when Shop is off so the refusal is explicit (FE-1). `330597803`

## Backend it talks to

GET `/member/shop/orders/` and `/member/shop/orders/:id/`. POST `/member/shop/orders/:id/cancel/`. Keys use `shopKeys.memberOrders` and the individual order key.

## Source

- [frontend/src/features/members/shopOrders/MemberShopOrdersPage.tsx](../../frontend/src/features/members/shopOrders/MemberShopOrdersPage.tsx)
- [frontend/src/features/shop/shopApi.ts](../../frontend/src/features/shop/shopApi.ts)
