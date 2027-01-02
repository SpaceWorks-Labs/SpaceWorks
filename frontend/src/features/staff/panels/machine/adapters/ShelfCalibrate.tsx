import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, Field, RelativeTime } from "../../../../../components/ui";
import { LoadedForm } from "../../../LoadedForm";
import { UnitLimitNote, useUnitLimited } from "../../../units/unitLimit";
import { adapterError, adapterErrorMessage, pointerName, targetTypeLabel } from "./adapterCopy";
import { adapterKeys, adaptersApi, type AdapterCommand, type Binding, type Pose, type TargetType } from "./adaptersApi";
import { useTargetLabel } from "./bindingTargets";
import { commandEnd } from "./followCommand";
import { PointerTargetSelect } from "./PointerTargetSelect";
import { StopFailed, StopNotice } from "./StopFailed";
import { COMMAND_WAIT_SECONDS, usePointerLight } from "./usePointerLight";
import { useStopCheck } from "./useStopCheck";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";
import { NumberTextInput } from "../../../../../components/ui/NumberTextInput";
import { readTypedNumber } from "../../../../../lib/typedNumber";

const STEPS = [1, 5, 20];
/** The longest a move leaves the light on (`CALIBRATION_SECONDS` on the server). */
const LIGHT_SECONDS = 60;
type Axes = Record<string, string>;
const asAxes = (pose: Pose["pose"]): Axes => Object.fromEntries(Object.entries(pose).map(([key, value]) => [key, String(value)]));
const readAxis = (text: string) => readTypedNumber(text, 15, "en-US");
const toPose = (axes: Axes): Pose["pose"] => Object.fromEntries(Object.entries(axes).flatMap(([key, text]) => { const read = readAxis(text); return read.state === "number" ? [[key, read.value]] : []; }));

/** Calibration: jog or aim the pointer, save the pose it reports for a location, and keep the saved list tidy. */
export function ShelfCalibrate({ makerspaceId, adapterId, binding }: { makerspaceId: number; adapterId: string; binding: Binding }) {
  const client = useQueryClient();
  const [step, setStep] = useState(5);
  // Numbers someone typed stay until the pointer is moved from here; until then the boxes follow what it reports (S3).
  const [typed, setTyped] = useState<Axes | null>(null);
  const [type, setType] = useState<TargetType>("storage_location");
  const [target, setTarget] = useState("");
  const [note, setNote] = useState("");
  useUnsavedWork(note !== "");
  const [clearing, setClearing] = useState<Pose | null>(null);
  const position = useQuery({ queryKey: adapterKeys.position(makerspaceId, binding.id), queryFn: () => adaptersApi.position(binding.id), refetchInterval: 3_000 });
  const poses = useQuery({ queryKey: adapterKeys.poses(makerspaceId, binding.id), queryFn: () => adaptersApi.poses(binding.id) });
  const label = useTargetLabel(makerspaceId, [{ target_type: "storage_location" }, { target_type: "item" }, { target_type: "box" }] as Binding[]);
  const reported = position.data?.pose;
  const axes: Axes = typed ?? (reported ? asAxes(reported) : { pan: "", tilt: "" });
  const refresh = () => { void client.invalidateQueries({ queryKey: adapterKeys.poses(makerspaceId, binding.id) }); };
  // Moving the pointer switches its light on (screens-02b-r4 F5).
  const light = usePointerLight(binding.id, pointerName(binding), adapterId);
  const check = useStopCheck("pointer", adapterId, binding.id, pointerName(binding));
  /** The last move, as the bridge answered it. */
  const [refused, setRefused] = useState<{ code: string } | null>(null);
  const moves = useRef(0);
  const moveOn = () => { setRefused(null); return ++moves.current; };
  useEffect(() => () => { moves.current += 1; }, []);
  const off = (keepalive?: boolean) => adaptersApi.indicate(binding.id, { mode: "clear" }, keepalive);
  const move = async (request: () => Promise<AdapterCommand>) => {
    const mine = moveOn();
    check.moveOn();
    const row = await light.turnOn(request, off, LIGHT_SECONDS, COMMAND_WAIT_SECONDS);
    stop.reset(); check.reset();
    // An older bridge may refuse a move it does not know (screens-02b-r5 F4). One that a stop ended is no refusal.
    void commandEnd(adapterId, row, () => moves.current === mine).then(end => { if (end?.status === "failed" && end.code !== "superseded") setRefused({ code: end.code }); });
  };
  const stop = useMutation({ networkMode: "always", mutationFn: () => light.turnOff(off), onSuccess: row => check.follow(row, off) });
  const jog = useMutation({ networkMode: "always", mutationFn: (step: { dx?: number; dy?: number }) => move(() => adaptersApi.jog(binding.id, step)), onSuccess: () => setTyped(null) });
  const aim = useMutation({ networkMode: "always", mutationFn: (pose: Pose["pose"]) => move(() => adaptersApi.aim(binding.id, pose)) });
  const save = useMutation({ mutationFn: () => adaptersApi.savePose(binding.id, { target_type: type, target_id: target, pose: toPose(axes), ...(note.trim() ? { note: note.trim() } : {}) }),
    onSuccess: () => { setNote(""); setTyped(null); refresh(); } });
  const clear = useMutation({ mutationFn: (row: Pose) => adaptersApi.clearPose(binding.id, { target_type: row.target_type, target_id: row.target_id }),
    onSuccess: () => { setClearing(null); refresh(); } });
  const pose = toPose(axes);
  // An axis typed unreadably is not left out of the pose: nothing moves or is saved until it is clear (line-web-04b r6).
  const ready = Object.keys(pose).length > 0 && !(typed && Object.values(typed).some(text => readAxis(text).state === "unreadable"));
  // The shelves serve every unit: a role limited to one unit aims the pointer and reads the positions, but changes none.
  const limited = useUnitLimited(makerspaceId);
  const error = jog.error ?? aim.error ?? save.error;
  const arrow = (text: string, name: string, move: { dx?: number; dy?: number }) =>
    <button type="button" className="desk-button min-h-11 min-w-11" aria-label={name} disabled={jog.isPending} onClick={() => jog.mutate(move)}>{text}</button>;
  return <div className="grid gap-6">
    <section className="grid gap-4 rounded-2xl border border-line bg-panel p-4" aria-label={t`Aim the pointer`}>
      <h3 className="title-section">{t`Aim the pointer`}</h3>
      <div className="flex flex-wrap items-center gap-6">
        <div className="grid grid-cols-3 gap-1" role="group" aria-label={t`Jog`}>
          <span />{arrow("▲", t`Jog up`, { dy: step })}<span />
          {arrow("◀", t`Jog left`, { dx: -step })}<span aria-hidden="true" className="grid place-items-center text-muted">●</span>{arrow("▶", t`Jog right`, { dx: step })}
          <span />{arrow("▼", t`Jog down`, { dy: -step })}<span />
        </div>
        <Field label={t`Step size`}><select className="desk-input" value={step} onChange={event => setStep(Number(event.target.value))}>
          {STEPS.map(size => <option key={size} value={size}>{size}</option>)}</select></Field>
      </div>
      <p className="text-sm text-muted" role="status">{reported ? t`Reported position:` : t`The pointer has not reported a position in the last five minutes.`}
        {reported ? ` ${Object.entries(reported).map(([key, value]) => `${key} ${value}`).join(", ")}` : ""}</p>
      <div className="flex flex-wrap items-end gap-3">
        {Object.keys(axes).map(key => <Field key={key} label={key} className="w-32 min-w-0"><NumberTextInput decimals={15} className="desk-input w-full min-w-0" value={axes[key]}
          onChange={text => setTyped({ ...axes, [key]: text })} /></Field>)}
        <button type="button" className="desk-button" disabled={!ready || aim.isPending} onClick={() => aim.mutate(pose)}>{t`Aim here`}</button>
        <button type="button" className="desk-button" onClick={() => { moveOn(); stop.mutate(); }}>{t`Stop pointing`}</button>
      </div>
      {refused ? <p role="alert" className="text-sm text-danger">{refused.code ? t`The bridge refused this move (${ph({ code: refused.code })}). It may need an update.` : t`The bridge refused this move. It may need an update.`}</p> : null}
      {stop.isError ? <StopFailed what="pointer" error={stop.error} button={t`Stop pointing`} /> : null}
      {stop.isError ? null : <StopNotice check={check} button={t`Stop pointing`} />}
    </section>
    <section className="grid gap-4 rounded-2xl border border-line bg-panel p-4" aria-label={t`Save this position`}>
      <h3 className="title-section">{t`Save this position`}</h3>
      {limited ? <UnitLimitNote /> : <><PointerTargetSelect makerspaceId={makerspaceId} type={type} onType={setType} value={target} onValue={setTarget} />
      <Field label={t`Note (optional)`}><input className="desk-input" maxLength={80} value={note} onChange={event => setNote(event.target.value)} /></Field>
      <button type="button" className="desk-button-primary justify-self-start" disabled={!target || !ready || save.isPending} onClick={() => save.mutate()}>
        {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save position`}</button></>}
    </section>
    {error ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(error)}</p> : null}
    <section className="grid gap-3" aria-label={t`Saved positions`}>
      <h3 className="title-section">{t`Saved positions`}</h3>
      <LoadedForm query={poses} message={adapterErrorMessage}>{saved => saved.length ? <ul className="grid gap-2">{saved.map(row => <li key={row.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-panel p-3">
        <div className="min-w-0 flex-1"><p className="font-semibold break-words">{label(row.target_type as TargetType, null, row.target_id)}</p>
          <p className="text-sm text-muted">{targetTypeLabel(row.target_type)} · {Object.entries(row.pose).map(([key, value]) => `${key} ${value}`).join(", ")}
            {row.note ? ` · ${row.note}` : ""} · <RelativeTime date={row.updated_at} /></p></div>
        {limited ? null : <><button type="button" className="desk-button" onClick={() => { setType(row.target_type as TargetType); setTarget(row.target_id);
          setTyped(asAxes(row.pose)); aim.mutate(row.pose); }}>{t`Re-calibrate`}</button>
        <button type="button" className="desk-button" aria-label={t`Clear ${ph({ label: label(row.target_type as TargetType, null, row.target_id) })}`} onClick={() => { clear.reset(); setClearing(row); }}>{t`Clear`}</button></>}
      </li>)}</ul> : <p className="text-sm text-muted">{t`No positions saved yet. Aim the pointer at a shelf, then save it.`}</p>}</LoadedForm>
    </section>
    <ConfirmDialog open={clearing !== null} tone="danger" title={clearing ? t`Clear the position of ${ph({ label: label(clearing.target_type as TargetType, null, clearing.target_id) })}?` : ""}
      message={t`The pointer can no longer find it until you calibrate it again.`} confirmLabel={t`Clear position`} cancelLabel={t`Keep`} pending={clear.isPending} error={adapterError(clear.error)}
      onCancel={() => setClearing(null)} onConfirm={() => { if (clearing) clear.mutate(clearing); }} />
  </div>;
}
