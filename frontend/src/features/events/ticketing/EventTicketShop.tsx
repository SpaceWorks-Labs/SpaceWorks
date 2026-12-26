import { LogoLoader } from "../../../components/LogoLoader";
import { t } from "@lingui/core/macro";
import { safeExternalUrl } from "../../../lib/urlSafety";
import { isRetryable, sessionUnknownMessage } from "../../../lib/api/errors";
import { useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { OrderSummary } from "./OrderSummary";
import { MemberAuthPanel } from "../../members/MemberAuthPanel";
import { AccountNotice, AccountPanelSection, type AuthMode } from "../../members/AccountNotice";
import { useMemberSession } from "../../shop/useShopSpace";
import { basketAmountUnclear, basketNeedsOption, basketRequest, emptyBasket, TicketShopPicker, type Basket } from "./TicketShopPicker";
import {
  fetchShop, placeOrder, policyLine, quoteOrder, ticketingKeys, unlockShop, type OrderQuote, type OrderRequest, type TicketShop,
} from "./ticketingApi";
import { useLeavingPage } from "./useLeavingPage";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const MESSAGES: Record<string, string> = {
  sold_out: t`Not enough places are left for that choice.`,
  order_limit: t`That quantity is not allowed for this ticket.`,
  amount_below_minimum: t`That amount is below the minimum for this ticket.`,
  access_code_invalid: t`That access code is not valid for this event.`,
  already_registered: t`You already have a place here. Untick “One of these is for me” to buy for others.`,
  price_changed: t`The price changed. Review the new total before paying.`,
  order_not_payable: t`This event does not take ticket orders.`,
  addon_unavailable: t`One of the add-ons is not available.`,
};

export function shopError(error: unknown) {
  if (!(error instanceof StructuredApiError)) return error ? t`Something went wrong. Try again.` : "";
  if (error.status === 401) return t`Sign in to buy tickets.`;
  return (error.code && MESSAGES[error.code]) || error.detail || error.message;
}

const emails = (text: string) => text.split(/[\s,;]+/).map(value => value.trim()).filter(Boolean);

/** G27-G30: choose tickets and add-ons, review the priced order with its policy, then pay. */
export function EventTicketShop({ makerspaceSlug, makerspaceId, publicToken, ordersHref, free = false }: {
  makerspaceSlug: string; makerspaceId: number; publicToken: string; ordersHref: (orderId: number) => string;
  /** #184: event charges are off here, so the same shop runs with no prices and settles free. */
  free?: boolean;
}) {
  const client = useQueryClient();
  const attempt = useRef<{ signature: string; key: string; body: OrderRequest } | null>(null);
  const inFlight = useRef(false);
  const { leaving, leave } = useLeavingPage();
  const [basket, setBasket] = useState<Basket>(emptyBasket);
  const [codes, setCodes] = useState("");
  const [promo, setPromo] = useState("");
  const [others, setOthers] = useState("");
  useUnsavedWork([others, codes, promo].some(Boolean) || Object.values(basket.tickets).some(Boolean));
  const [buyerAttends, setBuyerAttends] = useState(true);
  const [quote, setQuote] = useState<OrderQuote | null>(null);
  const [checkOptions, setCheckOptions] = useState(false);
  // persona-fx-public r2 F6: a signed-out buyer is told about the account before filling the basket, not after Review order.
  const [session, setSession] = useMemberSession();
  const [authMode, setAuthMode] = useState<AuthMode | null>(null);
  const [unlocked, setUnlocked] = useState<TicketShop | null>(null);
  const shopQuery = useQuery({ queryKey: ticketingKeys.shop(makerspaceSlug, publicToken),
    queryFn: () => fetchShop(makerspaceSlug, publicToken) });
  const shop = unlocked ?? shopQuery.data;
  const eventId = shop?.event_id ?? 0;
  const accessCodeId = useId();
  const unlock = useMutation({ mutationFn: () => unlockShop(makerspaceSlug, publicToken, emails(codes)), onSuccess: setUnlocked });
  const body = () => shop ? { ...basketRequest(basket, shop.ticket_types), promo_code: promo || undefined,
    access_codes: emails(codes), buyer_attends: buyerAttends, attendees: emails(others) } : { tickets: [] };
  const review = useMutation({ mutationFn: () => quoteOrder(makerspaceId, eventId, body()), onSuccess: setQuote });
  const pay = useMutation({
    mutationFn: ({ body, key }: { body: OrderRequest; key: string }) => placeOrder(makerspaceId, eventId, body, key),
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
  function clearQuote() { attempt.current = null; setQuote(null); }
  const submit = () => {
    if (inFlight.current || !quote) return;
    const request = body();
    const signature = JSON.stringify([makerspaceId, eventId, request]);
    if (attempt.current?.signature !== signature) {
      attempt.current = { signature, key: crypto.randomUUID(), body: { ...request, digest: quote.quote.digest } };
    }
    inFlight.current = true;
    pay.mutate(attempt.current);
  };
  if (shopQuery.isLoading) return <LogoLoader label={t`Loading tickets…`} />;
  if (!shop) return <ErrorText message={shopError(shopQuery.error) || t`Tickets are not available.`}
    onRetry={shopQuery.error && isRetryable(shopQuery.error) ? () => { void shopQuery.refetch(); } : undefined} />;
  // UIUX-AUDIT-1.0.0 (UX-A): a signed-out buyer signs in here instead of reading "Sign in to buy tickets." with no way to.
  const needsSignIn = [review.error, pay.error].some(error => error instanceof StructuredApiError && error.status === 401);
  const chosen = basketRequest(basket, shop.ticket_types).tickets.length > 0;
  const amountUnclear = basketAmountUnclear(basket, shop.ticket_types, shop.currency);
  const placing = pay.isPending || leaving;
  const change = (next: Basket) => { setBasket(next); clearQuote(); };
  return <fieldset className="grid min-w-0 gap-4" disabled={placing || review.isPending}>
    <TicketShopPicker tickets={shop.ticket_types} addons={shop.addons} currency={shop.currency}
      orderMax={shop.max_tickets_per_order} basket={basket} onChange={change} free={free} checkOptions={checkOptions} />
    <details className="grid gap-2"><summary className="cursor-pointer text-sm font-semibold">{t`Have a code?`}</summary>
      <div className="grid gap-1 text-sm"><label htmlFor={accessCodeId}>{t`Access code`}</label>
        <span className="flex gap-2"><input id={accessCodeId} className="desk-input flex-1" value={codes} onChange={event => { setCodes(event.target.value); clearQuote(); }} />
          <button type="button" className="desk-button" disabled={!codes.trim() || unlock.isPending} onClick={() => unlock.mutate()}>{t`Unlock`}</button></span>
      </div>
      {shop.promo_codes_enabled && !free ? <label className="grid gap-1 text-sm">{t`Promo code`}
        <input className="desk-input" value={promo} onChange={event => { setPromo(event.target.value); clearQuote(); }} /></label> : null}
      {unlock.error ? <ErrorText message={shopError(unlock.error)} /> : null}
    </details>
    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={buyerAttends}
      onChange={event => { setBuyerAttends(event.target.checked); clearQuote(); }} />{t`One of these is for me`}</label>
    <label className="grid gap-1 text-sm">{t`Emails of the other people (optional; you can add them later)`}<textarea className="desk-input" rows={2} value={others} onChange={event => { setOthers(event.target.value); clearQuote(); }} /></label>
    {!quote ? <p className="text-sm text-muted">{policyLine(shop.policy)}</p> : <OrderSummary quote={quote} />}
    {needsSignIn || authMode ? <AccountPanelSection focus={Boolean(authMode)}><MemberAuthPanel embedded makerspaceSlug={makerspaceSlug} key={authMode ?? "login"} initialMode={authMode ?? "login"}
      context={<p className="text-sm text-muted">{t`Sign in to buy tickets. Your choices stay on this page.`}</p>}
      onAuthenticated={() => { review.reset(); pay.reset(); setAuthMode(null); setSession("authenticated"); }} /></AccountPanelSection>
      : review.error || pay.error ? <ErrorText message={shopError(pay.error ?? review.error)} />
      : session === "anonymous" ? <AccountNotice action="order" onOpen={setAuthMode} />
      : session === "unknown" ? <ErrorText message={sessionUnknownMessage()} onRetry={() => setSession("restoring")} /> : null}
    {quote ? <button type="button" className="desk-button-brand w-full" disabled={placing} onClick={submit}>
      {placing ? <><BoxArt size={16} mono />{t`Placing order…`}</> : Number(quote.quote.total) > 0 ? t`Continue to payment` : t`Confirm order`}</button>
      : <button type="button" className="desk-button-brand w-full" disabled={!chosen || amountUnclear || review.isPending} onClick={reviewBasket}>
        {review.isPending ? <><BoxArt size={16} mono />{t`Pricing…`}</> : t`Review order`}</button>}
  </fieldset>;
}
