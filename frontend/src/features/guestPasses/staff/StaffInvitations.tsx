import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText } from "../../../components/ui";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { guestErrorText, guestKeys, guestStaffApi } from "../api";

/** Addresses staff or members invited whose guest has done nothing yet. It never says whether an address has an account (2292b, 2335). */
export function StaffInvitations({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const open = useQuery({ queryKey: guestKeys.staffInvitations(makerspaceId), queryFn: () => guestStaffApi.invitations(makerspaceId) });
  const takeBack = useMutation({
    mutationFn: (id: number) => guestStaffApi.withdrawInvitation(makerspaceId, id),
    onSettled: () => client.invalidateQueries({ queryKey: guestKeys.all(makerspaceId) }),
  });
  if (open.isError) return <ErrorText message={guestErrorText(open.error)} onRetry={isRetryable(open.error) ? () => void open.refetch() : undefined} />;
  const rows = Array.isArray(open.data) ? open.data : [];
  if (!rows.length && !takeBack.error) return null;
  return <section aria-labelledby="open-guest-invitations" className="grid gap-2">
    <h3 id="open-guest-invitations" className="title-section">{t`Waiting for the guest to accept`}</h3>
    <ul className="grid gap-2">
      {rows.map((row) => <li key={row.id} className="flex min-w-0 flex-wrap items-center gap-3 rounded-2xl border border-line bg-panel p-4">
        <div className="min-w-0 flex-1 basis-56">
          <p className="font-semibold text-ink [overflow-wrap:anywhere]">{row.email}</p>
          <p className="text-sm text-muted">{row.product_name || t`Guest pass`} · {formatDate(row.day)}{row.sponsor_name ? ` · ${t`Guest of ${ph({ sponsorName: row.sponsor_name })}`}` : ""}</p>
          {row.blocked_by ? <p className="mt-1 text-sm text-warn-ink">{row.blocked_by === "sponsor"
            ? t`The guest can't accept this: the sponsor can't sponsor guests here any more. Take it back and invite them again with another sponsor.`
            : t`The guest can't accept this: the person who sent it can't give out passes any more. Take it back and invite them again.`}</p> : null}
        </div>
        <button type="button" className="desk-button-ghost min-h-11" disabled={takeBack.isPending} aria-label={t`Take back the invitation to ${ph({ address: row.email })}`}
          onClick={() => takeBack.mutate(row.id)}>{t`Take back`}</button>
      </li>)}
    </ul>
    {takeBack.error ? <ErrorText message={guestErrorText(takeBack.error)}
      onRetry={isRetryable(takeBack.error) && takeBack.variables !== undefined ? () => takeBack.mutate(takeBack.variables!) : undefined} /> : null}
  </section>;
}
