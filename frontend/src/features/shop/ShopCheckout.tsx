import { LogoLoader } from "../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { ErrorText } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { sessionUnknownMessage } from "../../lib/api/errors";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { forgetAttempt, nextAttempt, type Attempt } from "./checkoutAttempt";
import { emptyGuest, GuestIdentityFields, guestReady, type GuestIdentity } from "./GuestIdentityFields";
import {
  changedQuote, isUnpaid, placeShopOrder, quoteCart, shopErrorMessage, shopKeys, unavailableShopVariants, type OrderRequest, type ShopQuote, type ShopSummary,
} from "./shopApi";
import { earlierOrderNotice, ShopOrderPlaced, type Placed } from "./ShopOrderPlaced";
import { ShopPolicyNotes } from "./ShopPolicyNotes";
import { forgetPickupEvent, initialPickup, pickupEventWhen, type PickupEvent } from "./pickupPreference";
import { ShopQuoteSummary } from "./ShopQuoteSummary";
import { cartRequest, type CartLine } from "./useShopCart";
import type { MemberSession } from "./useShopSpace";
import { BoxArt } from "../../components/BoxSpinner";
import { safeExternalUrl } from "../../lib/urlSafety";
import { forgetAccountlessCheckouts, rememberShopCheckout } from "../../lib/checkoutReturn";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { agreeToLeave, useUnsavedWork } from "../../lib/unsavedWork";

/** Review and place: policy first, the server's quote, who is buying, then pay online or at the desk. No effects here. */
export function ShopCheckout({ slug, shop, lines, session, onSession, onPlaced, onRemoveUnavailable, path }: {
  slug: string; shop: ShopSummary; lines: CartLine[]; session: MemberSession; onSession: (next: MemberSession) => void;
  onPlaced: () => void; onRemoveUnavailable?: (ids: number[]) => void; path: (part?: string) => string;
}) {
  const queryClient = useQueryClient();
  const signedIn = session === "authenticated";
  const request = cartRequest(lines);
  const [guest, setGuest] = useState<GuestIdentity>(emptyGuest);
  const [signIn, setSignIn] = useState(false);
  // Only the first check hides the page: a Retry after an outage keeps the typed details and the emailed code (screens-08-r3 F4).
  const checking = session === "restoring";
  const [answered, setAnswered] = useState(!checking);
  if (!checking && !answered) setAnswered(true);
  // #135 Q-S18: an event page's merch link opens the checkout with that event's pickup chosen.
  const [start] = useState(() => initialPickup(slug, shop.pickup_events));
  const [pickup, setPickup] = useState<"space" | number>(start.pickup);
  const pickupEvents: PickupEvent[] = start.extra ? [...shop.pickup_events, start.extra] : shop.pickup_events;
  const signature = JSON.stringify(request);
  const [changedState, setChangedState] = useState<{ signature: string; quote: ShopQuote } | null>(null);
  const changed = changedState?.signature === signature ? changedState.quote : null;
  const setChanged = (next: ShopQuote | null) => setChangedState(next ? { signature, quote: next } : null);
  const [placed, setPlaced] = useState<Placed | null>(null);
  const [earlier, setEarlier] = useState(""); // a retry's key returned an earlier order that is closed (line-web-04a-r3 F2)
  const quoteQuery = useQuery({ queryKey: shopKeys.quote(slug, signedIn, request), enabled: request.length > 0 && session !== "restoring" && !placed,
    queryFn: () => quoteCart(slug, request, signedIn), retry: false });
  const quote = changed ?? quoteQuery.data;
  const labelFor = (variantId: number) => lines.find(line => line.variantId === variantId)?.label ?? "";
  // SH-3: one Idempotency-Key per checkout attempt (same basket, pickup and buyer). A double submit or a retry after a
  // lost response reuses it, so the server hands back the first order instead of charging twice. A new attempt gets a new key.
  const attempt = useRef<Attempt | null>(null);
  const inFlight = useRef(false); // a second click lands before the re-render that disables the button
  const attemptKey = () => {
    attempt.current = nextAttempt(slug, attempt.current, JSON.stringify([signature, pickup, signedIn]),
      signedIn ? "" : guest.email.trim().toLowerCase());
    return attempt.current.key;
  };
  const place = useMutation({
    mutationFn: () => {
      const body: OrderRequest = { lines: request, quote_digest: quote?.digest, pickup_at: pickup === "space" ? "space" : "event",
        ...(pickup === "space" ? {} : { pickup_event_id: pickup }),
        ...(signedIn ? {} : { guest_name: guest.name.trim(), guest_email: guest.email.trim(), email_code: guest.code.trim() }) };
      return placeShopOrder(slug, body, signedIn, attemptKey());
    },
    onSuccess: result => {
      attempt.current = null;
      forgetAttempt(slug);
      // The same key returns the same order in any state (backend-B23 r3 F1). A cancelled, lapsed or refunded one
      // holds nothing: keep the basket and the pickup, say so, and let the next press order again with a new key.
      const notice = earlierOrderNotice(result.order);
      if (notice) { setEarlier(notice); return; }
      forgetPickupEvent(slug);
      onPlaced();
      const checkoutUrl = safeExternalUrl(result.checkout_url);
      // persona-fx-public r3 F1: a guest returns to /pay/complete; it must not show a pay link left earlier in the tab.
      if (checkoutUrl) { if (signedIn) forgetAccountlessCheckouts(); else rememberShopCheckout({ slug }); agreeToLeave(); window.location.assign(checkoutUrl); }
      // Online payment was expected but no usable address came back: the order keeps the short online hold, so the
      // page must say the payment did not open, not "pay at the desk" as if settled (line-web-04a-r2 F10).
      else setPlaced({ ...result, signedIn, paymentNotOpened: shop.pay_online && isUnpaid(result.order.status) && Number(result.order.amount_due) > 0 });
    },
    onSettled: () => { inFlight.current = false; },
    onError: error => {
      // The key is kept on every other refusal: an earlier try may already have placed the order (its answer lost),
      // and a refused order stores nothing, so reusing the key is safe. Only a key the server rejects is replaced.
      if (error instanceof StructuredApiError && error.code === "idempotency_key_reused") {
        attempt.current = null;
        forgetAttempt(slug);
      }
      const next = changedQuote(error);
      if (next) { setChanged(next); queryClient.setQueryData(shopKeys.quote(slug, signedIn, request), next); }
    },
  });
  useUnsavedWork(!signedIn && !placed && Object.values(guest).some(Boolean));
  if (placed) return <ShopOrderPlaced placed={placed} path={path} />;
  if (!lines.length) return null;
  if (checking && !answered) return <LogoLoader label={t`Checking your sign-in…`} />;
  // An outage is not "signed out": say so. A shop with guest orders still takes one, any other shop waits for the answer.
  const unknown = (session === "unknown" || checking) && !signIn;
  const waits = unknown && !shop.guest_checkout;
  const needsAccount = !signedIn && !waits && (!shop.guest_checkout || signIn);
  const unavailable = [...new Set([...unavailableShopVariants(quoteQuery.error), ...unavailableShopVariants(place.error)])]
    .filter(id => lines.some(line => line.variantId === id));
  const ready = Boolean(quote) && !quoteQuery.error && !unavailable.length && !quoteQuery.isFetching && !checking && (signedIn || guestReady(guest));
  const due = Number(quote?.amount_due ?? 0) > 0;
  const payOnline = shop.pay_online && due;
  return <div className="grid gap-4">
    <ShopPolicyNotes shop={shop} />
    {pickupEvents.length ? <label className="grid gap-1 text-sm font-semibold text-ink">{t`Where will you collect it?`}<select className="desk-input min-h-11 font-normal" value={String(pickup)} onChange={event => {
        setPickup(event.target.value === "space" ? "space" : Number(event.target.value));
      }}>
        <option value="space">{t`At ${ph({ shopName: shop.name })}`}</option>
        {pickupEvents.map(event => <option key={event.id} value={event.id}>
          {t`At ${ph({ title: event.title })} (${ph({ startsAt: pickupEventWhen(event, (shop as ShopSummary & { timezone?: string }).timezone) })})`}</option>)}
      </select></label> : null}
    {quoteQuery.isLoading ? <LiveStatus className="text-sm text-muted">{t`Pricing your basket…`}</LiveStatus> : null}
    {quoteQuery.error ? <p role="alert" className="text-sm text-danger">{shopErrorMessage(quoteQuery.error, labelFor)}</p> : null}
    {unavailable.length ? <div className="grid justify-items-start gap-2">
      <ul className="grid gap-1 text-sm text-danger">{unavailable.map(id => <li key={id}>{t`${ph({ labelFor: labelFor(id) })} · No longer on sale`}</li>)}</ul>
      {onRemoveUnavailable ? <button type="button" className="desk-button" disabled={place.isPending}
        onClick={() => { place.reset(); onRemoveUnavailable(unavailable); }}>{t`Remove unavailable items`}</button> : null}
    </div> : null}
    {changed ? <p role="alert" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">
      {t`Prices changed since you looked. This is the new total; confirm to place the order at this price.`}</p> : null}
    {quote ? <ShopQuoteSummary quote={quote} /> : null}
    {unknown ? <div aria-busy={checking}><ErrorText message={sessionUnknownMessage()} onRetry={() => { if (!checking) onSession("restoring"); }} /></div> : null}
    {needsAccount ? <MemberAuthPanel embedded makerspaceSlug={slug}
      context={<p className="text-sm text-muted">{shop.guest_checkout ? t`Sign in to order with your account.` : t`Sign in to order from this shop.`}</p>}
      onAuthenticated={() => { setSignIn(false); setChanged(null); onSession("authenticated"); }} />
      : !signedIn && !waits ? <GuestIdentityFields slug={slug} value={guest} onChange={setGuest} onSignIn={() => setSignIn(true)} /> : null}
    {earlier ? <p role="alert" className="rounded-xl border border-line bg-surface p-3 text-sm text-ink">{earlier}</p> : null}
    {place.error && !changed ? <p role="alert" className="text-sm text-danger">{shopErrorMessage(place.error, labelFor)}</p> : null}
    {!needsAccount && !waits ? <button type="button" className="desk-button-brand min-h-11 w-full" disabled={!ready || place.isPending}
      onClick={() => { if (inFlight.current) return; inFlight.current = true; setEarlier(""); place.mutate(); }}>
      {place.isPending ? <><BoxArt size={16} mono />{t`Placing your order…`}</> : changed ? t`Confirm the new total` : payOnline ? t`Continue to payment` : due ? t`Place order, pay at the desk` : t`Place order`}
    </button> : null}
  </div>;
}
