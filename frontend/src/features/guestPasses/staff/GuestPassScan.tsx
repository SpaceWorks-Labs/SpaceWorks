import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../../staff/StaffListContext";
import { useMutation } from "@tanstack/react-query";

import { ErrorText, Field, StatusPill } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { formatZonedDateTime } from "../../../lib/format";
import { guestErrorText, guestStaffApi, type ScanResult } from "../api";
import { entitlementSummary, passKindLabel, scanReasonLabel } from "../labels";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** A guest-pass QR carries `gp1.<id>.<signature>` (decision 223 L4). */
export const isGuestPassToken = (value: string) => /^gp1\.\d+\.[A-Za-z0-9_-]+$/.test(value.trim());

/** What one desk scan says about a pass. Reads only: scanning never changes the pass. */
export function GuestPassScanResult({ result }: { result: ScanResult }) {
  const zone = useContext(StaffListContext).makerspace?.timezone; // the pass ends on the space's clock (space-clock-r2 F5)
  // aud-a11y-r2 F4: its callers mount it with the answer, so the answer goes to the always-mounted announcer.
  return <LiveStatus as="div" className={`grid gap-1 rounded-control border p-3 text-sm ${result.valid ? "border-success" : "border-danger-line"}`}>
    <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">
      <StatusPill tone={result.valid ? "success" : "danger"} label={result.valid ? t`Valid pass` : t`Not valid`} />
      {result.holder_name || t`Unknown guest`}{result.kind ? <span className="font-normal text-muted"> · {passKindLabel(result.kind)}</span> : null}
    </p>
    {result.valid
      ? <p className="text-muted">{result.valid_until ? t`Valid until ${ph({ validUntil: formatZonedDateTime(result.valid_until, zone) })}.` : null} {entitlementSummary(result.entitlements)}</p>
      : <p className="text-danger">{scanReasonLabel(result.reason)}</p>}
  </LiveStatus>;
}

/** Desk check of a guest pass: type or paste the code from the guest's phone or wallet pass. */
export function GuestPassScan({ makerspaceId }: { makerspaceId: number }) {
  const [token, setToken] = useState("");
  const scan = useMutation({ mutationFn: (value: string) => guestStaffApi.scan(makerspaceId, value.trim()) });
  const errors = placeFieldErrors(scan.error, ["token"], scan.error ? guestErrorText(scan.error) : "");
  return <section aria-label={t`Check a guest pass`} className="grid gap-2 rounded-2xl border border-line p-4">
    <h3 className="title-section">{t`Check a guest pass`}</h3>
    <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => { event.preventDefault(); if (token.trim() && !scan.isPending) scan.mutate(token); }}>
      <Field label={t`Pass code`} error={errors.on("token")} hint={t`Scan the guest's QR in the Scanner tab, or paste the code here.`} className="min-w-0 flex-1 basis-56">
        <input className="desk-input" autoComplete="off" value={token} disabled={scan.isPending} onChange={(event) => { setToken(event.target.value); scan.reset(); }} />
      </Field>
      <button className="desk-button min-h-11" type="submit" disabled={!token.trim() || scan.isPending}>{scan.isPending ? <><BoxArt size={16} mono />{t`Checking…`}</> : t`Check pass`}</button>
    </form>
    {scan.data ? <GuestPassScanResult result={scan.data} /> : null}
    {errors.general ? <ErrorText message={errors.general}
      onRetry={scan.error && isRetryable(scan.error) && !scan.isPending ? () => scan.mutate(token) : undefined} /> : null}
  </section>;
}
