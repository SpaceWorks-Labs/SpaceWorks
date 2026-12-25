import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { isRetryable } from "../../../../../lib/api/errors";
import { Field, StatusPill } from "../../../../../components/ui";
import { adapterErrorMessage, pointerName } from "./adapterCopy";
import { adapterKeys, adaptersApi, type Binding, type IndicateMode, type TargetType } from "./adaptersApi";
import { useTargetOptions } from "./bindingTargets";
import { PointerTargetSelect } from "./PointerTargetSelect";
import { StopFailed } from "./StopFailed";
import { COMMAND_WAIT_SECONDS, usePointerLight } from "./usePointerLight";
import { LogoLoader } from "../../../../../components/LogoLoader";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

const SECONDS = 60;
type Aim = { target_type: TargetType; target_id: string };

/** "Walk the shelves": the pointer visits each storage location in turn so staff can check labels and bins by eye. */
export function ShelfWalk({ makerspaceId, binding }: { makerspaceId: number; binding: Binding }) {
  const { options, loading } = useTargetOptions(makerspaceId, "storage_location");
  const poses = useQuery({ queryKey: adapterKeys.poses(makerspaceId, binding.id), queryFn: () => adaptersApi.poses(binding.id) });
  const [index, setIndex] = useState<number | null>(null);
  // The server holds the light at or below the pointer's own on-time limit, so the pill goes out with it.
  const limit = binding.effective_config?.max_on_seconds?.value ?? binding.config?.max_on_seconds;
  const seconds = Math.min(SECONDS, typeof limit === "number" ? limit : SECONDS);
  const [lit, setLit] = useState<string | null>(null);
  const [out, setOut] = useState(false);
  /** The last place sent, still possibly lit after moving on to one that has no saved position. */
  const [last, setLast] = useState<string | null>(null);
  useEffect(() => {
    if (lit === null) return;
    const timer = window.setTimeout(() => { setLit(null); setOut(true); }, seconds * 1000);
    return () => window.clearTimeout(timer);
  }, [lit, seconds]);
  /** A stop that failed stays on screen until a stop, or a new light in its place, gets through. */
  const [stopError, setStopError] = useState<unknown>(null);
  const end = () => { setLast(null); setLit(null); setOut(false); setIndex(null); };
  // "always": offline, a command must fail now, not wait and move the light when the connection returns.
  const light = usePointerLight(binding.id, pointerName(binding));
  const point = useMutation({ networkMode: "always", mutationFn: ({ mode, id }: { mode: IndicateMode; id: string }): Promise<unknown> => {
    const send = (next: IndicateMode, keepalive?: boolean) => adaptersApi.indicate(binding.id, { mode: next, target_type: "storage_location", target_id: id, duration_seconds: SECONDS }, keepalive);
    const off = (keepalive?: boolean) => send("clear", keepalive);
    return mode === "clear" ? light.turnOff(off) : light.turnOn(() => send(mode), off, SECONDS, COMMAND_WAIT_SECONDS);
  },
    onMutate: value => { const before = last; if (value.mode === "point") setLast(value.id); return before; },
    onError: (error, value, before) => { if (value.mode === "clear") setStopError(error); else if (!isRetryable(error)) setLast(before ?? null); },
    onSuccess: (_sent, value) => { setStopError(null); if (value.mode === "point") setLit(value.id); else end(); } });
  const stopping = point.isPending && point.variables.mode === "clear";
  const calibrated = new Set((poses.data ?? []).filter(row => row.target_type === "storage_location").map(row => row.target_id));
  const current = index === null ? null : options[index];
  const go = (next: number) => { const row = options[next]; if (!row) return; setIndex(next); setLit(null); setOut(false); if (calibrated.has(row.value)) { point.mutate({ mode: "point", id: row.value }); } else point.reset(); };
  // The walk ends only when the light is known to be off (screens-02b-r2 F5).
  const stop = () => { if (last) point.mutate({ mode: "clear", id: last }); else end(); };
  if (loading) return <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" />;
  if (!options.length) return <p className="text-sm text-muted">{t`No storage locations yet. Give inventory items a storage location first.`}</p>;
  return <div className="grid gap-4">
    <p className="text-sm text-muted">{t`The pointer lights one storage location at a time, for up to ${seconds} seconds. Choose Next location when you are ready. Locations without a saved position are skipped with a note.`}</p>
    {current ? <div className="grid gap-3 rounded-2xl border border-line bg-panel p-4">
      <LiveStatus as="div" className="grid gap-3"><p className="text-sm text-muted">{t`Location ${ph({ number: (index ?? 0) + 1 })} of ${ph({ count: options.length })}`}</p>
      <p className="title-section break-words">{current.label}</p></LiveStatus>
      {/* The light's state speaks on its own, apart from the location, so a change does not repeat the place (aud-a11y-r3 F5). */}
      <LiveStatus as="div">{calibrated.has(current.value) ? lit === current.value && !stopping ? <StatusPill label={t`Pointing now`} tone="success" />
        : point.isPending ? <StatusPill label={stopping ? t`Stopping…` : t`Sending…`} tone="neutral" /> : out ? <StatusPill label={t`The light went out`} tone="neutral" /> : null
        : <StatusPill label={t`No saved position. Calibrate it first.`} tone="warn" />}</LiveStatus>
      {stopError ? <StopFailed what="pointer" error={stopError} /> : null}
      {point.isError && point.variables.mode !== "clear" ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(point.error)}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" disabled={stopping || (index ?? 0) === 0} onClick={() => go((index ?? 0) - 1)}>{t`Previous`}</button>
        <button type="button" className="desk-button-primary" disabled={stopping || (index ?? 0) >= options.length - 1} onClick={() => go((index ?? 0) + 1)}>{t`Next location`}</button>
        {out || point.isError ? <button type="button" className="desk-button" onClick={() => go(index ?? 0)}>{t`Point again`}</button> : null}
        <button type="button" className="desk-button" onClick={stop}>{t`Stop`}</button>
      </div>
    </div> : <button type="button" className="desk-button-primary justify-self-start" onClick={() => go(0)}>{t`Walk the shelves`}</button>}
  </div>;
}

/** The one-off "Indicate" button: point at (or light up) a single storage location, item or box. */
export function ShelfIndicate({ makerspaceId, binding }: { makerspaceId: number; binding: Binding }) {
  const [type, setType] = useState<TargetType>("storage_location");
  const [target, setTarget] = useState("");
  const [mode, setMode] = useState<IndicateMode>("point");
  const [seconds, setSeconds] = useState(30);
  const [done, setDone] = useState("");
  // What may still be lit. It outlives a change of type or target, so Stop always reaches it (screens-02b F16).
  const [pointed, setPointed] = useState<Aim | null>(null);
  const [stopError, setStopError] = useState<unknown>(null);
  const light = usePointerLight(binding.id, pointerName(binding));
  const run = useMutation({ networkMode: "always", mutationFn: ({ next, at }: { next: IndicateMode; at: Aim }): Promise<unknown> => {
    const off = (keepalive?: boolean) => adaptersApi.indicate(binding.id, { mode: "clear", ...at }, keepalive);
    return next === "clear" ? light.turnOff(off) : light.turnOn(() => adaptersApi.indicate(binding.id, { mode: next, ...at, duration_seconds: seconds }), off, seconds, COMMAND_WAIT_SECONDS);
  },
  onMutate: ({ next, at }) => { const before = pointed; if (next !== "clear") setPointed(at); return before; },
  // A refusal means nothing was sent; after a lost connection the command may still have arrived.
  onError: (error, { next }, before) => { if (next === "clear") setStopError(error); if (!isRetryable(error)) setPointed(before ?? null); },
  onSuccess: (_row, { next }) => { setStopError(null); if (next === "clear") setPointed(null); setDone(next === "clear" ? t`Stopped.` : t`Sent. The pointer should be pointing now.`); } });
  const stopAt = pointed ?? (target ? { target_type: type, target_id: target } : null);
  return <section className="grid gap-4 rounded-2xl border border-line bg-panel p-4" aria-label={t`Indicate`}>
    <h3 className="title-section">{t`Indicate`}</h3>
    <PointerTargetSelect makerspaceId={makerspaceId} type={type} onType={setType} value={target} onValue={setTarget} />
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`How`}><select className="desk-input" value={mode} onChange={event => setMode(event.target.value as IndicateMode)}>
        <option value="point">{t`Point at it`}</option><option value="light">{t`Light it up`}</option></select></Field>
      <Field label={t`For how long (seconds)`}><input className="desk-input" type="number" min={1} max={600} value={seconds} onChange={event => setSeconds(Math.min(600, Math.max(1, Number(event.target.value) || 1)))} /></Field>
    </div>
    {stopError ? <StopFailed what="pointer" error={stopError} button={t`Stop pointing`} /> : null}
    {run.isError && run.variables.next !== "clear" ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(run.error)}</p> : null}
    {done && !run.isError ? <LiveStatus className="text-sm text-muted">{done}</LiveStatus> : null}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-primary" disabled={!target || run.isPending} onClick={() => { setDone(""); run.mutate({ next: mode, at: { target_type: type, target_id: target } }); }}>{t`Indicate`}</button>
      <button type="button" className="desk-button" disabled={!stopAt} onClick={() => { setDone(""); if (stopAt) run.mutate({ next: "clear", at: stopAt }); }}>{t`Stop pointing`}</button>
    </div>
  </section>;
}
