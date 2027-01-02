import { LogoLoader } from "../../components/LogoLoader";
import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Smartphone } from "lucide-react";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { ConfirmDialog, EmptyState, ErrorText, ListRow, PagePager, RelativeTime, StatusPill } from "../../components/ui";
import { forgetKnownDevice, listKnownDevices, type KnownDevice } from "./knownDevicesApi";
import { invalidateAccountSecurity, knownDevicesKey } from "./securityQueries";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

/**
 * Devices that passed the unusual-sign-in check (S-B). Forgetting one means its next sign-in
 * asks for the extra check again; it does not sign that device out.
 */
export function KnownDevicesList() {
  const client = useQueryClient();
  const [forgetting, setForgetting] = useState<KnownDevice>();
  const [notice, setNotice] = useState("");
  // The page lives in the URL (decision 2084) so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("page") ?? 1);
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
  const setPage = (next: number, replace = false) => setParams(current => {
    const updated = new URLSearchParams(current);
    if (next === 1) updated.delete("page"); else updated.set("page", String(next));
    return updated;
  }, { replace });
  const query = useQuery({ queryKey: [...knownDevicesKey, page], queryFn: () => listKnownDevices(page), retry: false });
  const leaving = useStepBackPage(query, page, next => setPage(next, true));
  const forget = useMutation({ mutationFn: (id: number) => forgetKnownDevice(id), onSuccess: () => {
    setForgetting(undefined);
    setNotice(t`Device forgotten. Its next sign-in will ask for the extra check.`);
    void invalidateAccountSecurity(client);
  }, onError: () => setForgetting(undefined) });
  if (query.isLoading || (leaving && !query.data)) return <LogoLoader label={t`Loading devices…`} size={48} className="min-h-16 py-3" />;
  if (query.error && !leaving) return <ErrorText message={authErrorMessage(query.error, t`Couldn't load your devices. Try again.`)} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  const devices = query.data?.results ?? [];
  const days = query.data?.remembered_days;
  const label = (device: KnownDevice) => device.label || t`Unknown device`;
  return <div className="grid gap-4">
    <p className="text-sm text-muted">{days ? plural(days, { one: "After a sign-in passes the extra check, we remember that browser so it isn't asked every time (for # day after its last sign-in). A remembered device never skips two-step sign-in. Forget any you don't recognise.", other: "After a sign-in passes the extra check, we remember that browser so it isn't asked every time (for # days after its last sign-in). A remembered device never skips two-step sign-in. Forget any you don't recognise." })
      : t`After a sign-in passes the extra check, we remember that browser so it isn't asked every time. A remembered device never skips two-step sign-in. Forget any you don't recognise.`}</p>
    {devices.length ? <ul className="grid gap-3">{devices.map(device => <li key={device.id}><ListRow title={label(device)}
      identityContent={<span aria-hidden="true" className="grid h-11 w-11 shrink-0 place-items-center rounded-full border border-line bg-surface text-accent-ink"><Smartphone size={20} /></span>}
      meta={<Trans>Last checked <RelativeTime date={device.last_verified_at} inline /></Trans>}
      right={<div className="flex flex-wrap items-center gap-2">
        {device.current ? <StatusPill tone="info" label={t`This device`} /> : null}
        <button type="button" className="desk-button min-h-11" disabled={forget.isPending} aria-label={t`Forget ${ph({ label: label(device) })}`}
          onClick={() => setForgetting(device)}>{t`Forget`}</button>
      </div>} /></li>)}</ul>
      : <EmptyState message={t`No remembered devices yet.`} />}
    <PagePager page={page} setPage={setPage} count={query.data?.count} next={query.data?.next} disabled={query.isFetching} />
    <p role="status" className="text-sm text-ink empty:sr-only">{notice}</p>
    {forget.error ? <ErrorText message={authErrorMessage(forget.error, t`Couldn't forget that device. Try again.`)} /> : null}
    <ConfirmDialog open={Boolean(forgetting)} title={t`Forget this device?`} confirmLabel={t`Forget device`} pending={forget.isPending}
      message={forgetting ? t`${ph({ label: label(forgetting) })} will need the extra check at its next sign-in. It stays signed in until then.` : t`This device will need the extra check at its next sign-in. It stays signed in until then.`}
      onCancel={() => setForgetting(undefined)} onConfirm={() => { if (forgetting) forget.mutate(forgetting.id); }} />
  </div>;
}
