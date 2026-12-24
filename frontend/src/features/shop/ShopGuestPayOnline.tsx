import { t } from "@lingui/core/macro";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StructuredApiError } from "../../lib/api";
import { isUnpaid, restartGuestCheckout, shopErrorMessage, shopKeys, type ShopBuyerOrder } from "./shopApi";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";
import { rememberShopCheckout } from "../../lib/checkoutReturn";

/**
 * DEFECTS-UXA B1 (closes UX-A P1 M2): a guest who left the hosted checkout pays online again from the order link.
 * The server reuses a live checkout page or opens a new one, so a second click never charges twice; the button
 * stays busy while the browser leaves for the provider. A refusal (`order_not_payable`) refreshes the order, so
 * the page shows what changed (paid, expired, cancelled) instead of offering the button again.
 */
export function ShopGuestPayOnline({ slug, token, order, payOnline }: {
  slug: string; token: string; order: ShopBuyerOrder; payOnline: boolean;
}) {
  const queryClient = useQueryClient();
  const restart = useMutation({
    mutationFn: () => restartGuestCheckout(slug, token),
    onSuccess: result => {
      const url = requireUrl(safeExternalUrl(result.checkout_url), t`The checkout address is invalid.`);
      rememberShopCheckout({ slug, token }); // persona-fx-public r3 F1: its own entry for the return page
      window.location.assign(url);
    },
    onError: error => {
      if (error instanceof StructuredApiError && error.code === "order_not_payable") {
        void queryClient.invalidateQueries({ queryKey: shopKeys.status(slug, token) });
      }
    },
  });
  const refused = restart.error instanceof StructuredApiError && restart.error.code === "order_not_payable";
  if (!payOnline || !isUnpaid(order.status) || Number(order.amount_due) <= 0) return null;
  const leaving = restart.isPending || restart.isSuccess;
  return <div className="grid gap-2">
    {refused ? null : <button type="button" className="desk-button-brand min-h-11 w-full" disabled={leaving}
      onClick={() => { if (!leaving) restart.mutate(); }}>
      {leaving ? t`Opening payment…` : t`Pay online`}
    </button>}
    {restart.error ? <p role="alert" className="text-sm text-danger">{shopErrorMessage(restart.error)}</p> : null}
  </div>;
}
