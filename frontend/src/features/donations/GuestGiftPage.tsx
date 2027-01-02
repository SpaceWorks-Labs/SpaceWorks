import { useState } from "react";
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { Card } from "../../components/ui";
import { safeExternalUrl } from "../../lib/urlSafety";
import { StructuredApiError } from "../../lib/api";
import { DonationShell } from "./DonationShell";
import { DonationClientError, claimIsOpen, donationKeys, donationsApi, giveError } from "./donationsApi";
import { forgetGiftCheckout, giftMayBePaid, rememberGiftCheckout } from "./giftCheckout";
import { GuestClaimNotice } from "./GuestClaimNotice";
import { GiftStatusView } from "./GiftStatusView";
import { GuestPaidClaim } from "./GuestPaidClaim";
import { isRetryable } from "../../lib/api/errors";
import { usePageRestored } from "../../lib/usePageRestored";
import { agreeToLeave } from "../../lib/unsavedWork";

/** A guest's own gift, reached only by the signed link they were given (or emailed with the receipt). */
export function GuestGiftPage() {
  const { token = "" } = useParams();
  const client = useQueryClient();
  const [claimed, setClaimed] = useState(false);
  // This tab was at the provider's checkout with this gift, so the answer may still be on its way (screens-07 r2 F5).
  const [mayBePaid, setMayBePaid] = useState(() => giftMayBePaid(token));
  const gift = useQuery({ queryKey: donationKeys.gift(token), queryFn: () => donationsApi.gift(token), retry: false,
    enabled: Boolean(token), refetchOnWindowFocus: mayBePaid ? "always" : false });
  const pay = useMutation({
    mutationFn: async () => {
      const result = await donationsApi.checkout(token);
      if (result.checkout_url && !safeExternalUrl(result.checkout_url)) throw new DonationClientError(t`The checkout address is invalid.`);
      return result;
    },
    onSuccess: result => {
      const url = safeExternalUrl(result.checkout_url);
      if (url) { rememberGiftCheckout(token); agreeToLeave(); window.location.assign(url); }
      else client.setQueryData(donationKeys.gift(token), result);
    },
  });
  // Back from the hosted checkout: the button works again, and the gift is read again in case it was paid (screens-07 F16).
  usePageRestored(() => { pay.reset(); setMayBePaid(giftMayBePaid(token)); void gift.refetch(); });
  if (gift.error instanceof StructuredApiError && gift.error.status === 404) {
    return <DonationShell title={t`Your gift`} state={{ status: "ready" }}>
      <Card><p className="text-sm">{t`This link isn't valid any more. Check the latest email from the space.`}</p></Card>
    </DonationShell>;
  }
  // DEFECTS-UXA B2: the server now says when a claim is open, so Pay online stays away after a reload too.
  const ownClaim = gift.data?.offline?.claim ?? null;
  const claimOpen = claimed || claimIsOpen(ownClaim);
  const confirming = mayBePaid && gift.data?.status === "pending" && !claimOpen;
  const state = gift.isLoading ? { status: "loading" as const } : gift.error ? { status: "error" as const,
    error: isRetryable(gift.error) ? (t`Couldn't load your gift.`) : t`This content is no longer available for your access.`, onRetry: isRetryable(gift.error) ? () => { void gift.refetch(); } : undefined } : { status: "ready" as const };
  return <DonationShell title={t`Your gift`} state={state}>
    {gift.data ? <div className="grid gap-3">
      {/* UIUX-AUDIT-1.0.0 (UX-A): once the giver says they paid offline, Pay online goes away so nobody pays twice. */}
      <GiftStatusView gift={gift.data} taxReceiptHref={donationsApi.taxReceiptUrl(token)} onPayOnline={claimOpen ? undefined : () => pay.mutate()}
        paying={pay.isPending || pay.isSuccess && Boolean(pay.data?.checkout_url)} />
      {confirming ? <Card><div className="grid gap-3">
        <p className="text-sm">{t`If you just paid online, your payment is being confirmed. This can take a minute.`}</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button min-h-11" disabled={gift.isFetching} onClick={() => { void gift.refetch(); }}>{t`Refresh`}</button>
          <button type="button" className="desk-button-ghost min-h-11" onClick={() => { forgetGiftCheckout(); setMayBePaid(false); }}>{t`I didn't pay online`}</button>
        </div></div></Card> : null}
      {gift.data.status === "pending" && ownClaim && !claimed ? <GuestClaimNotice claim={ownClaim} /> : null}
      {/* line-web-02-r8 F2: a refetch after the claim says `claimable: false`; keep this instance so the thanks stays. */}
      {gift.data.status === "pending" && !confirming && (claimed || gift.data.offline?.claimable && !claimIsOpen(ownClaim)) ? <GuestPaidClaim token={token} timeZone={gift.data.timezone} onClaimed={() => setClaimed(true)} /> : null}
      {pay.error ? <p role="alert" className="text-sm text-danger">{t`Online payment isn't available right now. Pay offline, or try again later. (${ph({ giveError: giveError(pay.error) })})`}</p> : null}
      <p className="text-xs text-muted">{t`Keep this link private: anyone with it can see this gift.`}</p>
    </div> : null}
  </DonationShell>;
}
