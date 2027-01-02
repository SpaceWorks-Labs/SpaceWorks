import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { ErrorText, PagePager, StatusPill } from "../../../components/ui";
import { memberRequest } from "../../../lib/api";
import { useCopyText } from "../../../lib/useCopyText";
import { useUpiQr } from "../../members/MemberPaymentOffline";
import { PayNextStep } from "../../payments/PayNextStep";
import { GuestInvitations } from "./GuestInvitations";
import { guestErrorText, guestKeys, guestMemberApi, type HolderPass, type MemberWaiver } from "../api";
import { entitlementSummary, passKindLabel, passStatusLabel, passStatusTone, passWindow } from "../labels";
import { BoxArt } from "../../../components/BoxSpinner";
import { requireUrl, safeDownloadOrExternalUrl } from "../../../lib/urlSafety";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const WALLET_LABELS: Record<string, string> = { apple: t`Add to Apple Wallet`, google: t`Save to Google Wallet` };

/**
 * The holder's own passes (decision 223): what each allows, the waiver step, wallet buttons and,
 * after enough visits, the invitation to join; above them the passes staff offer them. Renders nothing for someone
 * with neither.
 */
/** `timeZone`: the space's; a pass covers the space's days (space-clock-r2 F5). */
type Props = { makerspaceId: number; paymentsHref: string; joinSlot?: (passId: number) => ReactNode; timeZone?: string };

export function MyGuestPasses(props: Props) {
  return <><GuestInvitations makerspaceId={props.makerspaceId} /><HeldPasses {...props} /></>;
}

function HeldPasses({ makerspaceId, paymentsHref, joinSlot, timeZone }: Props) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  // The page is the last key part, so invalidating `guestKeys.mine` still refreshes every page (F9).
  const mine = useQuery({ queryKey: [...guestKeys.mine(makerspaceId), page], queryFn: () => guestMemberApi.mine(makerspaceId, page),
    retry: false, placeholderData: keepPreviousData });
  useStepBackPage(mine, page, setPage);
  const accept = useMutation({
    mutationFn: ({ passId, version }: { passId: number; version?: string }) => guestMemberApi.acceptWaiver(makerspaceId, passId, version),
    onSuccess: () => { void client.invalidateQueries({ queryKey: guestKeys.mine(makerspaceId) }); void client.invalidateQueries({ queryKey: ["presence"] }); },
    // P7-F11: a waiver published while the person was reading answers 409 `waiver_changed` with the new text.
    // Show that text in place; accepting again sends its version.
    onError: (error) => {
      if (!(error instanceof StructuredApiError) || error.code !== "waiver_changed") return;
      const next = error.body.waiver as MemberWaiver | undefined;
      if (typeof next?.has_waiver === "boolean") client.setQueryData(guestKeys.waiver(makerspaceId), next);
      else void client.invalidateQueries({ queryKey: guestKeys.waiver(makerspaceId) });
    },
  });
  const waiverChanged = accept.error instanceof StructuredApiError && accept.error.code === "waiver_changed";
  const wallet = useMutation({
    mutationFn: async ({ passId, platform }: { passId: number; platform: string }) =>
      requireUrl(safeDownloadOrExternalUrl((await guestMemberApi.wallet(makerspaceId, passId, platform)).url), t`The download address is invalid.`),
    // Apple's download link lives for a minute, so it opens straight away.
    onSuccess: (url) => { window.location.assign(url); },
  });
  if (mine.isLoading) return <LogoLoader label={t`Loading your passes…`} />;
  if (mine.error && isRetryable(mine.error)) return <QueryErrors queries={[mine]} />;
  if (mine.isError) return null; // Feature off (404) or signed out: the section simply isn't there.
  const passes = mine.data?.results ?? mine.data?.passes ?? [];
  if (!passes.length && page === 1) return null;
  const latest = passes[0];
  return <section aria-labelledby="my-passes-title" className="desk-panel grid gap-4 p-5">
    <div><h2 id="my-passes-title" className="title-panel">{t`My passes`}</h2>
      <p className="mt-1 text-sm text-muted">{t`${ph({ visits30d: mine.data?.visits_30d ?? 0 })} visits in the last 30 days.`}</p></div>
    <ul className="grid gap-3">
      {passes.map((pass) => <PassCard key={pass.id} pass={{ ...pass, makerspaceId, timeZone }} paymentsHref={paymentsHref}
        accepting={accept.isPending && accept.variables?.passId === pass.id} onAccept={(version) => accept.mutate({ passId: pass.id, version })}
        walletPending={wallet.isPending} onWallet={(platform) => wallet.mutate({ passId: pass.id, platform })} />)}
    </ul>
    <PagePager page={page} setPage={setPage} count={mine.data?.count} next={mine.data?.next} disabled={mine.isFetching} />
    {waiverChanged ? <p role="alert" className="text-sm text-warn-ink">{t`The waiver changed while you were reading it. Read the new text and accept it again.`}</p>
      : accept.error ? <ErrorText message={guestErrorText(accept.error)}
      onRetry={isRetryable(accept.error) && accept.variables !== undefined ? () => accept.mutate(accept.variables!) : undefined} /> : null}
    {wallet.error ? <ErrorText message={guestErrorText(wallet.error)}
      onRetry={isRetryable(wallet.error) && wallet.variables ? () => wallet.mutate(wallet.variables!) : undefined} /> : null}
    {mine.data?.should_prompt_join ? <div className="grid gap-2 rounded-2xl border border-accent p-4">
      <p className="title-section">{t`Enjoying your visits?`}</p>
      <p className="text-sm text-muted">{t`You've visited ${ph({ visits30d: mine.data.visits_30d })} times recently. Become a member to keep coming without a pass.`}</p>
      {joinSlot && latest ? joinSlot(latest.id) : null}
    </div> : null}
  </section>;
}

function PassCard({ pass, paymentsHref, accepting, onAccept, walletPending, onWallet }: {
  pass: HolderPass & { makerspaceId: number; timeZone?: string }; paymentsHref: string; accepting: boolean; onAccept: (version?: string) => void; walletPending: boolean; onWallet: (platform: string) => void;
}) {
  const live = pass.status === "active" || pass.status === "issued";
  return <li className="grid gap-2 rounded-2xl border border-line p-4">
    <div className="flex flex-wrap items-center gap-2">
      <p className="title-section">{passKindLabel(pass.kind)}</p>
      <StatusPill tone={passStatusTone(pass.status)} label={passStatusLabel(pass.status)} />
    </div>
    <p className="text-sm text-muted">{passWindow(pass.valid_from, pass.valid_until, pass.timeZone)}{pass.sponsor_name ? ` · ${t`Guest of ${ph({ sponsorName: pass.sponsor_name })}`}` : ""}</p>
    <p className="text-sm text-ink">{entitlementSummary(pass.entitlements)}</p>
    {live && pass.payment_status === "pending" ? <LiveStatus as="div" className="text-sm text-warn-ink">{t`This day pass goes live once it is paid.`}<PayNextStep paymentsHref={paymentsHref} /></LiveStatus> : null}
    {live && pass.waiver_required && !pass.waiver_accepted ? <WaiverStep makerspaceId={pass.makerspaceId} accepting={accepting} onAccept={onAccept} /> : null}
    {live && pass.waiver_accepted ? <p className="text-sm text-success-ink">{t`Waiver accepted.`}</p> : null}
    {live && pass.code ? <PassCode code={pass.code} /> : null}
    {live && pass.wallet_platforms?.length ? <div className="flex flex-wrap gap-2">
      {pass.wallet_platforms.map((platform) => <button key={platform} type="button" className="desk-button-ghost min-h-11" disabled={walletPending}
        onClick={() => onWallet(platform)}>{WALLET_LABELS[platform] ?? platform}</button>)}
    </div> : null}
  </li>;
}

/** The code the desk checks, as a QR to scan and as text to type; the same one a wallet pass carries (decision 2263a). */
function PassCode({ code }: { code: string }) {
  const qr = useUpiQr(code);
  const clip = useCopyText();
  return <div className="flex flex-wrap items-center gap-4">
    {qr ? <img src={qr} className="aspect-square w-56 max-w-full rounded-control border border-line bg-white p-2" alt={t`QR code of your guest pass`} />
      : <div aria-hidden="true" className="grid aspect-square w-56 max-w-full place-items-center rounded-control border border-line text-xs text-muted">{t`Drawing QR…`}</div>}
    <div className="grid min-w-0 flex-1 basis-56 gap-2">
      <p className="text-sm text-muted">{t`Show this at the desk. Staff can scan it or type the code.`}</p>
      <p className="text-sm font-semibold text-ink">{t`Pass code`}</p>
      <p className="code-text break-all text-base text-ink">{code}</p>
      <button type="button" className="desk-button-ghost min-h-11 justify-self-start" onClick={() => void clip.copy(code)}>{clip.status === "copied" ? t`Copied` : t`Copy code`}</button>
      {clip.message ? <p role={clip.role} className={`text-sm ${clip.status === "failed" ? "text-danger" : "text-muted"}`}>{clip.message}</p> : null}
    </div>
  </div>;
}

/** The space's current waiver, shown before the guest accepts it: since 1.0.0 a live pass holder
 *  may read it. Accepting waits for the text; only a failed read falls back to the desk. */
function WaiverStep({ makerspaceId, accepting, onAccept }: { makerspaceId: number; accepting: boolean; onAccept: (version?: string) => void }) {
  const waiver = useQuery({ queryKey: guestKeys.waiver(makerspaceId), retry: false,
    queryFn: () => memberRequest<MemberWaiver>(`/member/makerspaces/${makerspaceId}/waiver`) });
  return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`Accept the space's waiver before you arrive.`}</p>
    {waiver.isLoading ? <LogoLoader label={t`Loading the waiver…`} size={48} className="min-h-16 py-3" /> : null}
    {waiver.isSuccess && waiver.data.has_waiver ? <div tabIndex={0} role="region" aria-label={waiver.data.version ? t`Waiver, version ${ph({ version: waiver.data.version })}` : t`Waiver`}
      className="max-h-64 max-w-prose overflow-y-auto whitespace-pre-wrap break-words rounded-control border border-line p-3 text-sm text-muted">{waiver.data.body}</div> : null}
    {waiver.error ? <QueryErrors queries={[waiver]} /> : null}
    {waiver.isError ? <p className="text-sm text-muted">{t`Ask staff at the desk to show you the waiver text, or accept it there.`}</p> : null}
    <button type="button" className="desk-button-brand min-h-11" disabled={accepting || !waiver.isSuccess || !waiver.data.has_waiver} onClick={() => onAccept(waiver.data?.version)}>{accepting ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Accept waiver`}</button>
  </div>;
}
