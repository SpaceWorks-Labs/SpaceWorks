import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { Card, ConfirmDialog, EmptyState, ErrorBlock, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { BorrowerPicker } from "./handover/LoanPickers";
import { WalkInAccountLink } from "./WalkInAccountLink";

export type ClaimableMember = {
  /** Null for a live guest-pass holder (1.0.0), who borrows without a membership. */
  membership_id: number | null;
  user_id: number;
  display_name: string;
  username: string;
  is_walk_in: boolean;
  is_guest_pass?: boolean;
  pass_valid_until?: string | null;
  /** The active waiver is already accepted, signed or witnessed (screens-01a F12). */
  waiver_current?: boolean;
};

type ClaimCode = {
  id: number;
  membership_id: number;
  member_display_name: string;
  issued_by_id: number | null;
  issued_at: string;
  expires_at: string;
  consumed_at: string | null;
  revoked_at: string | null;
  status: "issued" | "consumed" | "revoked";
};

type IssuedClaimCode = ClaimCode & { code: string; qr_svg: string };

export function MemberClaimCodes({ makerspaceId }: { makerspaceId: number }) {
  const queryClient = useQueryClient();
  const queryKey = ["member-claim-codes", makerspaceId];
  const [membershipId, setMembershipId] = useState("");
  const [walkInUserId, setWalkInUserId] = useState("");
  const [issued, setIssued] = useState<IssuedClaimCode | null>(null);
  const [revokeClaim, setRevokeClaim] = useState<ClaimCode | null>(null);
  useEffect(() => {
    setMembershipId("");
    setWalkInUserId("");
    setIssued(null);
  }, [makerspaceId]);
  const active = useQuery({
    queryKey,
    queryFn: () =>
      staffRequest<ClaimCode[]>(
        `/admin/makerspaces/${makerspaceId}/member-claim-codes`,
      ),
  });
  const issue = useMutation({
    mutationFn: () =>
      staffRequest<IssuedClaimCode>(
        `/admin/makerspaces/${makerspaceId}/member-claim-codes`,
        {
          method: "POST",
          body: JSON.stringify({ membership_id: Number(membershipId) }),
        },
      ),
    onSuccess: (claim) => {
      setIssued(claim);
      void queryClient.invalidateQueries({ queryKey });
    },
  });
  const revoke = useMutation({
    mutationFn: (claimId: number) =>
      staffRequest<ClaimCode>(
        `/admin/makerspaces/${makerspaceId}/member-claim-codes/${claimId}/revoke`,
        { method: "POST" },
      ),
    onSuccess: (claim) => {
      if (issued?.id === claim.id) setIssued(null);
      void queryClient.invalidateQueries({ queryKey });
    },
  });
  const error = issue.error ?? revoke.error;

  return (
    <Card>
      <h2 className="title-section">{t`Member claim code`}</h2>
      <p className="text-sm text-muted">
        {t`Issue only while the walk-in is physically present. Hand over the code or QR; never email or text it.`}</p>
      <div className="mt-3 flex flex-col gap-2 md:flex-row">
        {/* UX-PRO-FIX-2 R1: search walk-ins on the server instead of a select of the first page.
            A claim code binds a membership, so a pick without one (a guest-pass holder) is not usable. */}
        <div className="min-w-0 flex-1"><BorrowerPicker makerspaceId={makerspaceId} label={t`Walk-in member`} walkIn value={walkInUserId}
          onChange={(userId, member) => { setWalkInUserId(userId); setMembershipId(member?.membership_id ? String(member.membership_id) : ""); }} /></div>
        <button
          className="desk-button-primary self-end"
          type="button"
          disabled={!membershipId || issue.isPending}
          onClick={() => issue.mutate()}
        >
          {issue.isPending ? <><BoxArt size={16} mono />{t`Issuing…`}</> : t`Issue claim code`}
        </button>
      </div>
      {/* A front desk without the member list has the button here (persona-fx-borrowers L5). */}
      {walkInUserId ? <WalkInAccountLink key={walkInUserId} makerspaceId={makerspaceId} userId={Number(walkInUserId)} /> : null}
      {issued ? (
        <div className="mt-4 grid gap-4 rounded-lg border border-line bg-surface p-4 md:grid-cols-[1fr_180px]">
          <div>
            <p className="text-sm font-semibold text-ink">{t`Hand this to ${ph({ memberDisplayName: issued.member_display_name })}`}</p>
            <p className="mt-2 break-all text-lg font-semibold text-ink">{issued.code}</p>
            <p className="mt-2 text-xs text-muted">
              {t`Expires ${ph({ expiresAt: new Date(issued.expires_at).toLocaleString(formatLocale()) })}. This code will not be shown again after you leave this view.`}</p>
          </div>
          <img
            className="mx-auto aspect-square w-full max-w-64 rounded-md border border-line bg-panel p-2"
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(issued.qr_svg)}`}
            alt={t`Claim code QR for ${ph({ memberDisplayName: issued.member_display_name })}`}
          />
        </div>
      ) : null}
      <div className="mt-4 grid gap-2">
        {active.data?.map((claim) => (
          <ListRow key={claim.id} title={claim.member_display_name}
            identity={{ kind: "avatar", name: claim.member_display_name, seed: String(claim.membership_id) }}
            meta={<span className="flex flex-wrap items-center gap-2"><StatusPill label={t`Active`} tone="success" /><span><Trans>Expires <RelativeTime date={claim.expires_at} inline /></Trans></span></span>}
            right={<button className="desk-button" type="button" disabled={revoke.isPending} onClick={() => setRevokeClaim(claim)}>{t`Revoke`}</button>} />
        ))}
        {active.isLoading ? <LogoLoader label={t`Loading active claim codes…`} size={48} className="min-h-16 py-3" /> : null}
        {active.isSuccess && !active.data?.length ? <EmptyState message={t`No active claim codes.`} /> : null}
      </div>
      {active.error ? <ErrorBlock error={active.error} resource={t`claim codes`} onRetry={isRetryable(active.error) ? () => void active.refetch() : undefined} /> : null}
      {error ? <p className="mt-3 text-sm text-danger" role="alert">{error.message}</p> : null}
      <ConfirmDialog open={revokeClaim !== null} tone="danger" title={t`Revoke this claim code?`}
        message={t`${ph({ memberDisplayName: revokeClaim?.member_display_name ?? "" })} will no longer be able to use it. Issue a new code if they still need one.`}
        confirmLabel={t`Revoke`} pending={revoke.isPending} onCancel={() => setRevokeClaim(null)}
        onConfirm={() => { if (revokeClaim) revoke.mutate(revokeClaim.id, { onSettled: () => setRevokeClaim(null) }); }} />
    </Card>
  );
}
