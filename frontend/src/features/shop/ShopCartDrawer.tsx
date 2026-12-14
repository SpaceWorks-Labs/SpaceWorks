import { useQuery } from "@tanstack/react-query";
import { t } from "@lingui/core/macro";
import { Modal } from "../../components/ui";
import { ShopCartLines } from "./ShopCartLines";
import { ShopCheckout } from "./ShopCheckout";
import { quoteCart, shopKeys, type ShopSummary } from "./shopApi";
import { cartRequest, type useShopCart } from "./useShopCart";
import { useMemberSession } from "./useShopSpace";

/** The basket sheet: edit lines, then check out in the same place. */
export function ShopCartDrawer({ open, onClose, slug, shop, cart, path }: {
  open: boolean; onClose: () => void; slug: string; shop: ShopSummary; cart: Omit<ReturnType<typeof useShopCart>, "removeMany"> & Partial<Pick<ReturnType<typeof useShopCart>, "removeMany">>;
  path: (part?: string) => string;
}) {
  const [session, setSession] = useMemberSession();
  const signedIn = session === "authenticated";
  const lines = cartRequest(cart.lines);
  const quote = useQuery({ queryKey: shopKeys.quote(slug, signedIn, lines), enabled: open && Boolean(lines.length) && session !== "restoring",
    queryFn: () => quoteCart(slug, lines, signedIn), retry: false });
  return <Modal open={open} onClose={onClose} title={t`Your basket`} size="xl">
    <div className="grid gap-5">
      <ShopCartLines lines={cart.lines} currency={quote.data?.currency ?? shop.currency} prices={quote.error ? undefined : quote.data?.lines} onQuantity={cart.setQuantity} onRemove={cart.remove} />
      <ShopCheckout slug={slug} shop={shop} lines={cart.lines} session={session} onSession={setSession}
        onPlaced={cart.clear} onRemoveUnavailable={cart.removeMany} path={path} />
    </div>
  </Modal>;
}
