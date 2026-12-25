import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../components/BoxSpinner";
import { ErrorText } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { formatPrice } from "../../../lib/money";
import { guestErrorText, guestKeys, guestMemberApi, type GuestInvitation } from "../api";

/**
 * Passes staff offer to the address this person confirmed (decision 2292b). The space learns who they are only when
 * they accept, and a priced pass is owed only then. Renders nothing without an open offer.
 */
export function GuestInvitations({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const offers = useQuery({ queryKey: guestKeys.invitations(makerspaceId), queryFn: () => guestMemberApi.invitations(makerspaceId), retry: false });
  const accept = useMutation({
    mutationFn: (offer: GuestInvitation) => guestMemberApi.acceptInvitation(makerspaceId, offer),
    onError: (error) => {
      // Show the present price at once, next to the message; the person accepts again or leaves it.
      if (!(error instanceof StructuredApiError) || error.code !== "offer_changed") return;
      const current = error.body.offer as GuestInvitation | undefined;
      if (current) client.setQueryData<GuestInvitation[]>(guestKeys.invitations(makerspaceId),
        (rows) => rows?.map((row) => row.id === current.id ? current : row));
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: guestKeys.mine(makerspaceId) });
      return client.invalidateQueries({ queryKey: guestKeys.invitations(makerspaceId) });
    },
  });
  if (offers.error && isRetryable(offers.error)) return <ErrorText message={guestErrorText(offers.error)} onRetry={() => void offers.refetch()} />;
  const rows = Array.isArray(offers.data) ? offers.data : [];
  if (!rows.length && !accept.error) return null;
  return <section aria-labelledby="guest-offers-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="guest-offers-title" className="title-panel">{t`Passes offered to you`}</h2>
      <p className="mt-1 text-sm text-muted">{t`The space sees your name only after you accept.`}</p></div>
    <ul className="grid gap-3">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line p-4">
        <div className="min-w-0 flex-1 basis-56">
          <p className="title-section">{row.product_name || t`Guest pass`}</p>
          <p className="text-sm text-muted">{formatDate(row.day)}{row.sponsor_name ? ` · ${t`Guest of ${ph({ sponsorName: row.sponsor_name })}`}` : ""}</p>
          <p className="text-sm text-ink">{Number(row.amount) > 0
            ? t`Costs ${ph({ price: formatPrice(row.amount, row.currency) })}. You owe it once you accept.` : t`Free`}</p>
        </div>
        <button type="button" className="desk-button-brand min-h-11" disabled={accept.isPending} onClick={() => accept.mutate(row)}>
          {accept.isPending && accept.variables?.id === row.id ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Accept pass`}</button>
      </li>)}
    </ul>
    {accept.error ? <ErrorText message={guestErrorText(accept.error)}
      onRetry={isRetryable(accept.error) && accept.variables !== undefined ? () => accept.mutate(accept.variables!) : undefined} /> : null}
  </section>;
}
