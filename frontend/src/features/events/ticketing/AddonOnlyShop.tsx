import { t } from "@lingui/core/macro";
import { safeExternalUrl } from "../../../lib/urlSafety";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShoppingBag } from "lucide-react";

import { ErrorText } from "../../../components/ui";
import { StructuredApiError, tenantPublicRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import type { PublicEventDetail } from "../eventTicketTypes";
import { shopError } from "./EventTicketShop";
import { OrderSummary } from "./OrderSummary";
import { basketNeedsOption, basketRequest, emptyBasket, TicketShopPicker, type Basket } from "./TicketShopPicker";
import { fetchShop, placeOrder, policyLine, quoteOrder, ticketingKeys, type OrderQuote } from "./ticketingApi";
import { useLeavingPage } from "./useLeavingPage";
import { BoxArt } from "../../../components/BoxSpinner";

/**
 * Hack-money G9 (`events.accepted_addons`): on an event that reviews registrations, a person whose place is
 * CONFIRMED may buy add-ons alone (a T-shirt, meals, a hardware kit). The order sells no seat and names no
 * attendees; it reuses the L6 quote -> place-order -> checkout flow with an empty ticket list.
 */
export function AddonOnlyShop({ makerspaceSlug, makerspaceId, publicToken, ordersHref, free = false }: {
  makerspaceSlug: string; makerspaceId: number; publicToken: string; ordersHref: (orderId: number) => string;
  /** #184: event charges are off here; add-ons are free and show no price. */
  free?: boolean;
}) {
  const [basket, setBasket] = useState<Basket>(emptyBasket);
  const [quote, setQuote] = useState<OrderQuote | null>(null);
  const [checkOptions, setCheckOptions] = useState(false);
  const client = useQueryClient();
  const key = useRef<string | null>(null);
  const inFlight = useRef(false);
  const { leaving, leave } = useLeavingPage();
  const event = useQuery({ queryKey: ["public-event", makerspaceSlug, publicToken], retry: false,
    queryFn: () => tenantPublicRequest<PublicEventDetail>(makerspaceSlug,
      `/public/${encodeURIComponent(makerspaceSlug)}/events/${encodeURIComponent(publicToken)}/`) });
  const approval = Boolean(event.data?.registration_requires_approval);
  const shopQuery = useQuery({ queryKey: ticketingKeys.shop(makerspaceSlug, publicToken), enabled: approval, retry: false,
    queryFn: () => fetchShop(makerspaceSlug, publicToken) });
  const shop = shopQuery.data;
  const eventId = shop?.event_id ?? 0;
  const body = () => ({ ...basketRequest(basket, []), tickets: [], buyer_attends: false, attendees: [] });
  const review = useMutation({ mutationFn: () => quoteOrder(makerspaceId, eventId, body()), onSuccess: setQuote });
  const pay = useMutation({
    mutationFn: (idempotencyKey: string) => placeOrder(makerspaceId, eventId, { ...body(), digest: quote?.quote.digest }, idempotencyKey),
    onSuccess: result => {
      // The key stays until the basket changes: a second press gets this same order back, never a second one (screens-05-r2 F2).
      void client.invalidateQueries({ queryKey: ticketingKeys.orders(makerspaceId) });
      const url = safeExternalUrl(result.checkout_url);
      leave(url ?? ordersHref(result.order.id));
    },
    onError: error => {
      if (error instanceof StructuredApiError && error.code === "price_changed") clearQuote();
    },
    onSettled: () => { inFlight.current = false; },
  });
  const reviewBasket = () => { setCheckOptions(true); if (shop && !basketNeedsOption(basket, shop.addons)) review.mutate(); };
  function clearQuote() { key.current = null; setQuote(null); }
  // The event allows add-ons, so a failed read is said; a refusal (404: no shop here) stays silent.
  const failed = [event, shopQuery].find(query => !query.data && query.error && isRetryable(query.error));
  if (failed) return <ErrorText resource={t`the add-ons for your place`} onRetry={() => void failed.refetch()} />;
  // Events without review sell add-ons with a ticket in the ordinary shop; nothing to add here.
  if (!approval || !shop || !shop.addons.length) return null;
  const placing = pay.isPending || leaving;
  const chosen = (body().addons ?? []).length > 0;
  return <section className="grid gap-3 rounded-xl border border-line p-4" aria-labelledby="addon-only-title">
    <h2 id="addon-only-title" className="title-section flex items-center gap-2"><ShoppingBag className="text-accent-ink" aria-hidden="true" />{t`Add-ons for your place`}</h2>
    <p className="text-sm text-muted">{t`Your place is confirmed. Add extras to it; you are not buying another seat.`}</p>
    <TicketShopPicker tickets={[]} addons={shop.addons} currency={shop.currency} orderMax={0} basket={basket}
      onChange={next => { if (!inFlight.current && !placing && !review.isPending) { setBasket(next); clearQuote(); } }} free={free} checkOptions={checkOptions} />
    {!quote ? <p className="text-sm text-muted">{policyLine(shop.policy)}</p> : <OrderSummary quote={quote} />}
    {review.error || pay.error ? <ErrorText message={shopError(pay.error ?? review.error)} /> : null}
    {quote ? <button type="button" className="desk-button-brand w-full" disabled={placing} onClick={() => {
      if (inFlight.current) return;
      key.current ??= crypto.randomUUID();
      inFlight.current = true;
      pay.mutate(key.current);
    }}>
      {placing ? <><BoxArt size={16} mono />{t`Placing order…`}</> : Number(quote.quote.total) > 0 ? t`Continue to payment` : t`Confirm order`}</button>
      : <button type="button" className="desk-button-brand w-full" disabled={!chosen || review.isPending} onClick={reviewBasket}>
        {review.isPending ? <><BoxArt size={16} mono />{t`Pricing…`}</> : t`Review add-ons`}</button>}
  </section>;
}
