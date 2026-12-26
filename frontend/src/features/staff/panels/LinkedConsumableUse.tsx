import { ph, t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { PendingIntake } from "../../inventory/contextualIntake";
import { formatZonedDateTime } from "../../../lib/format";
import { invalidateInventoryViews } from "../queryInvalidation";
import { definiteRefusal, submitLinkedUse, fetchLinkedUseSources, type LinkedUseBody, type UseSource } from "./linkedConsumableApi";
import { Field, PagePager } from "../../../components/ui";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/** Two plans can hold the same amounts, so each says what it is for, or its own number: never its place on the page. */
function sourceLabel(source: UseSource, timeZone?: string) {
  const amounts = t`${ph({ planned: source.planned_quantity })} planned · ${ph({ used: source.used_quantity })} used`;
  const number = `#${source.id}`;
  if (source.kind === "allocation") return `${t`Equipment request ${ph({ number: source.label || number })}`} · ${amounts}`;
  if (!source.label) return `${t`Consumable plan ${ph({ number })}`} · ${amounts}`;
  return [source.label, source.starts_at ? formatZonedDateTime(source.starts_at, timeZone) : "", amounts].filter(Boolean).join(" · ");
}

export function LinkedConsumableUse({ tenant, product, scope, owner, admitted, acquire, onLockChange, onBusyChange, timeZone }: { tenant: number; product: number; scope: string; owner: PendingIntake<LinkedUseBody>; admitted: () => boolean; acquire: () => (() => void) | undefined; onLockChange: (locked: boolean) => void; onBusyChange?: (busy: boolean) => void; timeZone?: string }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1); const [selection, setSelection] = useState<UseSource | null>(null);
  const [quantity, setQuantity] = useState("1"); const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false); const [denied, setDenied] = useState(false); const [message, setMessage] = useState("");
  const [uncertain, setUncertain] = useState(() => Boolean(owner.current(scope)));
  const wasUncertain = useRef(uncertain);
  useEffect(() => { onBusyChange?.(busy); return () => onBusyChange?.(false); }, [busy, onBusyChange]);
  useEffect(() => {
    const sync = () => { const exists = Boolean(owner.current(scope)); setUncertain(exists); onLockChange(exists); if (!exists) wasUncertain.current = false; };
    const unsubscribe = owner.subscribe(sync); sync(); return unsubscribe;
  }, [owner, scope, onLockChange]);
  const sources = useQuery({ queryKey: ["linked-consumable-sources", scope, product, page], enabled: !denied, retry: false, queryFn: () => { if (!admitted()) throw new Error(t`Session changed.`); return fetchLinkedUseSources(tenant, product, page); } });
  useStepBackPage(sources, page, setPage);
  async function send(body: Readonly<LinkedUseBody>) {
    if (!admitted()) { setDenied(true); return; }
    const release = acquire(); if (!release) return;
    setBusy(true); setMessage("");
    try {
      await submitLinkedUse(tenant, product, body);
      if (owner.complete(scope, body)) { onLockChange(false); wasUncertain.current = false; setUncertain(false); setSelection(null); setNote(""); setMessage(t`Use recorded.`); }
      void invalidateInventoryViews(client, tenant);
      void client.invalidateQueries({ queryKey: ["linked-consumable-sources", scope, product] });
    } catch (error) {
      const status = (error as { status?: number })?.status;
      // screens-02a-r2 F6: only the first send can be refused for certain; after an unknown result it may have been saved.
      if (definiteRefusal(error) && !wasUncertain.current) {
        if (owner.complete(scope, body)) { onLockChange(false); setMessage(status !== 400 && error instanceof Error && error.message ? error.message : t`Check the amount and try again.`); }
      }
      else { wasUncertain.current = true; setUncertain(true); setMessage(t`The result may be unknown. Retry the same use.`);
        if ([401, 403, 404].includes(status ?? 0)) { setDenied(true); setSelection(null); setNote(""); client.removeQueries({ queryKey: ["linked-consumable-sources", scope, product] }); } }
    } finally { release(); setBusy(false); }
  }
  const { value: amount, error: problem } = parseIntegerDraft(quantity, 1, 100000);
  function begin() {
    if (!admitted()) { setDenied(true); return; }
    if (!selection || amount === null) return;
    const release = acquire(); if (!release) return;
    const body = owner.begin(scope, { operation_id: crypto.randomUUID(), quantity: amount, note: note.trim(), allocation_id: selection.kind === "allocation" ? selection.id : null, plan_id: selection.kind === "plan" ? selection.id : null });
    onLockChange(true);
    release();
    void send(body);
  }
  if (denied) return <LiveStatus>{t`Linked use is unavailable for your access.`}</LiveStatus>;
  return <section className="grid gap-2 border-t border-line pt-4" data-replay-block><h3 className="text-sm font-semibold text-ink">{t`Record use against a plan`}</h3>
    {sources.isPending ? <LogoLoader label={t`Loading plans…`} size={48} className="min-h-16 py-3" /> : sources.isError ? <p className="text-sm text-danger" role="alert">{t`Plans are unavailable.`}</p> : <>
      {!sources.data.results.length ? <p className="text-sm text-muted">{t`No open plans or requests use this item.`}</p> : null}
      {sources.data.results.map(source => <button key={`${source.kind}:${source.id}`} type="button" className="desk-button justify-start text-left" disabled={busy || uncertain} aria-pressed={selection?.kind === source.kind && selection.id === source.id} onClick={() => setSelection(source)}>{sourceLabel(source, timeZone)}</button>)}
      <PagePager page={page} setPage={setPage} count={sources.data.count} next={sources.data.next} disabled={busy || uncertain} />
    </>}
    <Field label={t`How many were used`} error={problem ?? undefined}><input className="desk-input" type="number" min="1" max="100000" value={shownBoxText(quantity)} disabled={busy || uncertain} onChange={event => setQuantity(boxText(event.target))} /></Field>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Note (optional)`}<input className="desk-input font-normal" maxLength={200} value={note} disabled={busy || uncertain} onChange={event => setNote(event.target.value)} /></label>
    {uncertain ? <button type="button" className="desk-button w-fit" disabled={busy} onClick={() => { const body = owner.current(scope); if (body) void send(body); }}>{t`Retry the same use`}</button> : <button type="button" className="desk-button-primary w-fit" disabled={busy || !selection || amount === null} onClick={begin}>{t`Record linked use`}</button>}
    {message ? <LiveStatus>{message}</LiveStatus> : null}
  </section>;
}
