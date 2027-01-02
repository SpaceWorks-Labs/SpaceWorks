import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getAccessToken } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import type { Product } from "../../types/inventory";
import { waitlistApi, waitlistKeys, type WaitlistEntry } from "./waitlistApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LogoLoader } from "../../components/LogoLoader";
import { ConfirmDialog, ErrorText } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";

type WaitlistProduct = Pick<Product, "id" | "name">;

/**
 * The waitlist for an item that is out (`loans.waitlist`): join, see your place, or leave. Someone signed out is told
 * the list exists and where to sign in (`signIn`: this space has member accounts; screens-09 F18).
 */
export function WaitlistJoin({ makerspaceId, makerspaceSlug, signIn = false, product, features }: {
  makerspaceId?: number; makerspaceSlug?: string; signIn?: boolean; product: Pick<Product, "id" | "name" | "availability">; features?: readonly string[];
}) {
  const mode = useOptionalTenant()?.mode ?? "central";
  const out = product.availability?.label === "Unavailable";
  if (!makerspaceId || !out || !features?.includes("loans.waitlist")) return null;
  if (getAccessToken("person")) return <MyPlace key={product.id} makerspaceId={makerspaceId} makerspaceSlug={makerspaceSlug} product={product} />;
  if (!signIn || !makerspaceSlug) return null;
  const back = window.location.pathname + window.location.search + window.location.hash;
  return <div className="mt-4 grid gap-2">
    <p className="text-sm text-muted">{t`Everything is out. Sign in to join the waitlist and we'll hold one for you when it comes back.`}</p>
    <a className="desk-button w-fit" href={`${tenantPath(mode, makerspaceSlug, "member")}?next=${encodeURIComponent(back)}`}>{t`Sign in to join the waitlist`}</a>
  </div>;
}

function MyPlace({ makerspaceId, makerspaceSlug, product }: { makerspaceId: number; makerspaceSlug?: string; product: WaitlistProduct }) {
  const client = useQueryClient();
  const mine = useQuery({ queryKey: waitlistKeys.member(makerspaceId), queryFn: () => waitlistApi.mine(makerspaceId), retry: false });
  const [leaving, setLeaving] = useState(false);
  const refresh = () => {
    if (makerspaceSlug) void client.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] });
    void client.invalidateQueries({ queryKey: ["member", "borrowing-history"] });
    return client.invalidateQueries({ queryKey: waitlistKeys.member(makerspaceId) });
  };
  const join = useMutation({ throwOnError: false, mutationFn: () => waitlistApi.join(makerspaceId, product.id),
    onSuccess: entry => {
      client.setQueryData<WaitlistEntry[]>(waitlistKeys.member(makerspaceId), rows => [...(rows ?? []).filter(row => row.id !== entry.id), entry]);
      void refresh();
    } });
  const leave = useMutation({ throwOnError: false, mutationFn: (entryId: number) => waitlistApi.leave(makerspaceId, entryId),
    onSuccess: (_result, entryId) => {
      client.setQueryData<WaitlistEntry[]>(waitlistKeys.member(makerspaceId), rows => (rows ?? []).filter(row => row.id !== entryId));
      setLeaving(false);
      join.reset();
      void refresh();
    } });
  if (mine.isLoading) return <LogoLoader label={t`Checking the waitlist…`} size={32} className="mt-4 min-h-11" />;
  const entry = mine.data?.find(row => row.product === product.id && row.status !== "claimed");
  if (entry) return <div className="mt-4 grid gap-2">
    <PlaceText entry={entry} name={product.name} />
    <button className="desk-button-ghost w-fit" type="button" disabled={leave.isPending} onClick={() => { leave.reset(); setLeaving(true); }}>{t`Leave waitlist`}</button>
    <ConfirmDialog open={leaving} title={t`Leave the waitlist for ${ph({ productName: product.name })}?`} tone="danger"
      message={entry.status === "offered" ? t`The items held for you go to the next person in line.` : t`You lose your place in line.`}
      confirmLabel={t`Leave waitlist`} cancelLabel={t`Stay in line`} pending={leave.isPending} error={leave.error ?? undefined}
      onConfirm={() => leave.mutate(entry.id)} onCancel={() => setLeaving(false)} />
  </div>;
  return <div className="mt-4 grid gap-2">
    {mine.error ? <ErrorText message={isRetryable(mine.error) ? t`Couldn't check your place on the waitlist.` : mine.error.message}
      onRetry={isRetryable(mine.error) ? () => { void mine.refetch(); } : undefined} />
      : <button className="desk-button" type="button" disabled={join.isPending} onClick={() => join.mutate()}>
        {join.isPending ? <><BoxArt size={16} mono />{t`Joining…`}</> : t`Join the waitlist`}</button>}
    {join.error ? <p role="alert" className="text-sm text-danger">{join.error.message}</p> : null}
  </div>;
}

function PlaceText({ entry, name }: { entry: WaitlistEntry; name: string }) {
  return <LiveStatus className="text-sm text-muted">{entry.status === "offered"
    ? t`${ph({ productName: name })} is being held for you. Open your member area to request it.`
    : <>{entry.position ? t`You're number ${ph({ position: entry.position })} in line for ${ph({ productName: name })}.` : t`You're in line for ${ph({ productName: name })}.`}
      {" "}{t`When one comes back we hold it for you and let you know.`}</>}</LiveStatus>;
}
