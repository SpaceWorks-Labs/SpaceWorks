import { t } from "@lingui/core/macro";
import { fieldLabel } from "./payeeTemplates";
import { useEffect, useState } from "react";
import { memberRequest, staffRequest } from "../../../lib/api";
import { memberPayoutPath, payoutPath } from "./api";
import { reasonIsValid, scopeIdentity } from "./format";
import { usePrivateRequest } from "./usePrivateRequest";
import { ReasonCodeField } from "./ReasonCodeField";
import type { FinanceScope } from "./types";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Revealed details hide after this long; a warning comes 10 s before, with "Keep showing" (WCAG 2.2.1). */
const SHOWN_MS = 30_000;
const WARN_MS = SHOWN_MS - 10_000;

/** Both owner and finance inspect through the dedicated audited POST. */
type RevealProps = { obligationId: string; version: number; allowed?: boolean; reasonCodes?: readonly string[] }
  & ({ scope: FinanceScope; actorId?: never } | { actorId: number; scope?: never });
export function PayeeReveal({ scope, actorId, obligationId, version, allowed = false, reasonCodes }: RevealProps) {
  const identity = `${scopeIdentity(scope?.actorId ?? actorId ?? 0, scope?.makerspaceId)}:${obligationId}:${version}`;
  const request = usePrivateRequest<{ details: Record<string, string> }>(identity);
  const [reason, setReason] = useState("");
  const [warn, setWarn] = useState(false);
  const [kept, keep] = useState(0);
  const { clear } = request;
  useEffect(() => { if (!allowed) clear(); }, [allowed, clear]);
  useEffect(() => {
    if (!request.data) return;
    const warning = window.setTimeout(() => setWarn(true), WARN_MS);
    const timer = window.setTimeout(clear, SHOWN_MS);
    return () => { window.clearTimeout(warning); window.clearTimeout(timer); };
  }, [request.data, clear, kept]);
  if (!allowed) return null;
  const warning = Boolean(request.data) && warn;
  return <section aria-label={t`Private payee inspection`} className="grid gap-3 rounded-2xl border border-line p-4">
    <h2 className="font-semibold">{t`Inspect routing details`}</h2><p className="text-sm text-muted">{t`This access is audited. Details hide after 30 seconds or when you leave this view.`}</p>
    <ReasonCodeField label={t`Inspection reason code`} value={reason} onChange={setReason} codes={reasonCodes} />
    <button type="button" className="desk-button min-h-11" disabled={request.pending || !reasonIsValid(reason)} onClick={() => {
      const operation = crypto.randomUUID();
      setWarn(false);
      void request.run(signal => {
        const options = { method: "POST", cache: "no-store" as const, signal, headers: { "Idempotency-Key": operation },
          body: JSON.stringify({ operation_id: operation, expected_version: version, purpose: "verify_routing", reason_code: reason }) };
        return scope ? staffRequest(`${payoutPath(scope)}/${encodeURIComponent(obligationId)}/payee/reveal/`, options)
          : memberRequest(`${memberPayoutPath(obligationId)}/payee/reveal/`, options);
      });
    }}>{t`Reveal for inspection`}</button>
    {request.failed ? <p role="alert">{t`Details could not be revealed. Reauthenticate or reload and try again.`}</p> : null}
    <LiveStatus className={warning ? "text-sm text-warn-ink" : "sr-only"}>{warning ? t`The details hide in 10 seconds.` : ""}</LiveStatus>
    {warning ? <button type="button" className="desk-button min-h-11" onClick={() => { setWarn(false); keep(count => count + 1); }}>{t`Keep showing`}</button> : null}
    {request.data ? <><dl className="grid gap-2">{Object.entries(request.data.details).map(([key, value]) =>
      <div key={key}><dt className="text-sm text-muted">{fieldLabel(key)}</dt><dd className="break-all">{value}</dd></div>)}</dl>
      <button type="button" className="desk-button min-h-11" onClick={clear}>{t`Hide details`}</button></> : null}
  </section>;
}
