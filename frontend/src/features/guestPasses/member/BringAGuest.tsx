import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, Field, PagePager, StatusPill } from "../../../components/ui";
import { formatDate } from "../../../lib/format";
import { guestErrorText, guestKeys, guestMemberApi, operationId } from "../api";
import { OpenInvites } from "./OpenInvites";
import { passStatusLabel, passStatusTone } from "../labels";
import { memberAllowancesKey, useMemberAllowances } from "../../members/MemberAllowances";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/**
 * "Bring a guest" for an active member (decision 223 b). The answer is always the same sentence
 * whether or not the e-mail has an account, so nobody can probe who uses the space; only the
 * member's own limits (tenure, check-in, guest count) are refused by name.
 */
export function BringAGuest({ makerspaceId, signUpHref = "" }: { makerspaceId: number; signUpHref?: string }) {
  const client = useQueryClient();
  const [withdrawing, setWithdrawing] = useState<number | null>(null);
  const [email, setEmail] = useState("");
  useUnsavedWork(email !== "");
  const keys = useRef(new Map<string, string>());
  const [page, setPage] = useState(1);
  const guests = useQuery({ queryKey: [...guestKeys.sponsored(makerspaceId), page], queryFn: () => guestMemberApi.sponsored(makerspaceId, page),
    retry: false, placeholderData: keepPreviousData });
  useStepBackPage(guests, page, setPage);
  const invited = useQuery({ queryKey: guestKeys.sponsorInvites(makerspaceId), queryFn: () => guestMemberApi.sponsorInvites(makerspaceId),
    retry: false, enabled: guests.isSuccess });
  // #234 addendum 3(a): how many more guests this member may bring right now (the per-sponsor limit).
  const allowanceQuery = useMemberAllowances(makerspaceId);
  const allowance = allowanceQuery.data?.guest_passes ?? null;
  const noneLeft = allowance?.limit != null && allowance.remaining === 0;
  const refresh = () => {
    void client.invalidateQueries({ queryKey: memberAllowancesKey(makerspaceId) });
    return client.invalidateQueries({ queryKey: guestKeys.sponsored(makerspaceId) });
  };
  const invite = useMutation({
    mutationFn: (address: string) => {
      const scopedAddress = `${makerspaceId}:${address.toLowerCase()}`;
      const key = keys.current.get(scopedAddress) ?? operationId();
      keys.current.set(scopedAddress, key);
      return guestMemberApi.sponsor(makerspaceId, address, key);
    },
    onSuccess: async (_result, address) => {
      keys.current.delete(`${makerspaceId}:${address.toLowerCase()}`); setEmail("");
      await refresh();
    },
  });
  const takeBack = useMutation({
    mutationFn: (address: string) => guestMemberApi.takeBackInvite(makerspaceId, address),
    onSuccess: (_result, address) => {
      if (invite.variables?.toLowerCase() === address.toLowerCase()) invite.reset();
      return refresh();
    },
  });
  const withdraw = useMutation({ mutationFn: (passId: number) => guestMemberApi.revokeSponsored(makerspaceId, passId, ""),
    onSuccess: () => { setWithdrawing(null); return refresh(); } });
  const errors = placeFieldErrors(invite.error, ["email"], invite.error ? guestErrorText(invite.error) : "");
  const mayInvite = Boolean(email.trim() && !invite.isPending && !noneLeft);
  if (guests.error && isRetryable(guests.error)) return <QueryErrors queries={[guests, allowanceQuery]} />;
  if (guests.isError) return null; // Guest passes off here, or no longer a member.
  const rows = guests.data?.results ?? [];
  return <><QueryErrors queries={[allowanceQuery, invited]} />{<section aria-labelledby="bring-guest-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="bring-guest-title" className="title-panel">{t`Bring a guest`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Your guest needs an account here. They get a pass for today and see what it allows on their phone.`}</p>
      {allowance?.limit != null ? <p className="mt-1 text-sm text-ink">{t`You can bring ${ph({ allowanceRemaining: allowance.remaining ?? 0 })} more of ${ph({ allowanceLimit: allowance.limit })} guests right now.`}</p> : null}</div>
    <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); if (mayInvite) { takeBack.reset(); invite.mutate(email.trim()); } }}>
      <Field label={t`Guest's e-mail`} error={errors.on("email")} className="min-w-0 flex-1 basis-56">
        <input className="desk-input" type="email" autoComplete="off" value={email} disabled={invite.isPending} onChange={(event) => { setEmail(event.target.value); invite.reset(); }} />
      </Field>
      <button type="submit" className="desk-button-brand min-h-11" disabled={!mayInvite}
        title={noneLeft ? t`You have used all your places for today. Take back an invitation, withdraw a listed pass, or ask the desk.` : undefined}>{invite.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Bring guest`}</button>
    </form>
    <p className="text-sm text-muted">{t`Each address you invite today uses one place, also a wrong one, until you take it back or the day ends.`}</p>
    {noneLeft ? <LiveStatus className="text-sm text-muted">{t`You have used all your places for today. Take back an invitation, withdraw a listed pass, or ask the desk.`}</LiveStatus> : null}
    {invite.data ? <LiveStatus className="text-sm text-success-ink">{invite.data.detail}</LiveStatus> : null}
    {/* Decisions 2152, 2278: the same next steps after every invitation, so they never say whether the address has an account. */}
    {invite.data ? <LiveStatus className="text-sm text-muted">{t`Your guest appears here once they accept or check in.`}{" "}{t`Not listed below? They may need to create an account first, or they can come to the desk.`}
      {signUpHref ? <>{" "}{t`Share the sign-up page:`}{" "}<a className="break-all font-semibold text-brand-ink underline" href={signUpHref}>{new URL(signUpHref, window.location.origin).href}</a></> : null}</LiveStatus> : null}
    {invite.data ? <button type="button" className="desk-button-ghost min-h-11 justify-self-start" disabled={takeBack.isPending}
      onClick={() => takeBack.mutate(invite.variables)}>{t`Wrong address? Take it back`}</button> : null}
    {takeBack.data ? <LiveStatus className="text-sm text-success-ink">{takeBack.data.detail}</LiveStatus> : null}
    {takeBack.error ? <ErrorText message={guestErrorText(takeBack.error)}
      onRetry={isRetryable(takeBack.error) && takeBack.variables ? () => takeBack.mutate(takeBack.variables!) : undefined} /> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={invite.error && isRetryable(invite.error) && mayInvite ? () => invite.mutate(email.trim()) : undefined} /> : null}
    {guests.isLoading ? <LogoLoader label={t`Loading your guests…`} size={48} className="min-h-16 py-3" /> : null}
    <OpenInvites rows={Array.isArray(invited.data) ? invited.data : []} busy={takeBack.isPending} onTakeBack={(address) => takeBack.mutate(address)} />
    {rows.length ? <ul className="grid gap-2" aria-label={t`Your guests`}>
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-center gap-2 rounded-control border border-line p-3 text-sm">
        <span className="min-w-0 flex-1 basis-40 font-semibold text-ink">{row.guest_name || t`Guest`}<span className="font-normal text-muted"> · {formatDate(row.pass_date)}</span></span>
        <StatusPill tone={passStatusTone(row.status)} label={passStatusLabel(row.status)} />
        {row.items_outstanding ? <StatusPill tone="warn" label={t`Items still out`} /> : null}
        {row.status === "active" || row.status === "issued"
          ? <button type="button" className="desk-button-ghost min-h-11" disabled={withdraw.isPending} onClick={() => { withdraw.reset(); setWithdrawing(row.id); }}>{t`Withdraw pass`}</button> : null}
      </li>)}
    </ul> : null}
    <PagePager page={page} setPage={setPage} count={guests.data?.count} next={guests.data?.next} disabled={guests.isFetching} />
    {withdrawing !== null ? <ConfirmDialog open tone="danger" title={t`Withdraw pass`} confirmLabel={withdraw.error && isRetryable(withdraw.error) ? t`Retry` : t`Withdraw pass`}
      message={t`The guest can no longer use this pass. Any items they borrowed must still be returned.`}
      pending={withdraw.isPending} error={withdraw.error} onCancel={() => setWithdrawing(null)} onConfirm={() => withdraw.mutate(withdrawing)} /> : null}
  </section>}</>;
}
