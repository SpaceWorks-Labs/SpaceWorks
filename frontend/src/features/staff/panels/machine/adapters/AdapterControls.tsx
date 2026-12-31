import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog } from "../../../../../components/ui";
import { adapterErrorMessage, controlLabel } from "./adapterCopy";
import { adapterKeys, adaptersApi, type Binding } from "./adaptersApi";
import { LastStopNote, TaggedOutNote } from "./LastStopNote";
import { machineKey, noteStop, sendStart, startsOf } from "./machineStarts";
import { StopFailed } from "./StopFailed";
import { stopLast } from "./stopLast";
import { warnStopFailed } from "./stopWarning";
import { useStopCheck } from "./useStopCheck";
import { useOperationId } from "../../../eventProgramme/useOperationId";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

type Pending = { capability: string; command: string; params: Record<string, unknown>; label: string; danger?: boolean;
  /** The last stop the screen knew when the button was pressed (decision 2411). */
  afterStop?: string | null };
/** Commands people use to make a machine stop. */
const stops = (action: Pending) => action.command === "pause" || action.command === "cancel" || (action.command === "power" && action.params.on === false);
const UNLOCK_SECONDS = [5, 10, 30, 60];

type FailedStop = { action: Pending; error?: unknown };

/** Pause, resume, cancel and power for a `control` target, and unlock for a door. Each asks first, except Pause: it only
 *  makes the machine safer and can be undone (decision 2352). The server audits it with the staff actor. */
export function AdapterControls({ makerspaceId, adapterId, binding, name, disabled }: {
  makerspaceId: number; adapterId: string; binding: Binding; name: string; disabled: boolean;
}) {
  const client = useQueryClient();
  const [pending, setPending] = useState<Pending | null>(null);
  const [sent, setSent] = useState("");
  const check = useStopCheck("machine", adapterId, binding.id, name);
  const [seconds, setSeconds] = useState(10);
  const heldId = useId();
  // A lost answer to a start or an unlock is asked for again under the same key. A stop is a new command each time (screens-02b-r4 F2).
  const startId = useOperationId();
  const unlockId = useOperationId();
  const idOf = (action: Pending) => action.capability === "door.access" ? unlockId : startId;
  const send = ({ capability, command, params, afterStop }: Pending, operation: string) => adaptersApi.command(binding.id, capability, command, params, operation, afterStop);
  const sendStop = (action: Pending) => send(action, crypto.randomUUID()).then(row => { noteStop(client, makerspaceId, binding, row.id); return row; });
  // A stop that failed is still said after this screen is left, also when the answer comes later (screens-02b L3).
  const stopFailed = useRef<FailedStop | null>(null);
  const left = useRef(false);
  const warn = ({ action, error }: FailedStop) => warnStopFailed("machine", { key: binding.id, name, adapterId, error, retry: () => sendStop(action) });
  useEffect(() => { left.current = false; return () => { left.current = true; if (stopFailed.current) warn(stopFailed.current); }; }, []); // eslint-disable-line react-hooks/exhaustive-deps -- one binding for the life of this row
  const machine = machineKey(binding);
  const done = (action: Pending, row?: { status?: string; result_code?: string }) => {
    // A retry after a lost answer can get the old command back, which a tag-out has cancelled since.
    setSent(row?.status === "failed" && row.result_code === "machine_tagged_out" ? t`${ph({ actionLabel: action.label })} was not carried out: a tag-out cancelled it.`
      : t`${ph({ actionLabel: action.label })} sent to ${name}.`);
    void client.invalidateQueries({ queryKey: adapterKeys.commands(makerspaceId, adapterId) }); };
  // "always": offline, a command must fail now, not wait and act on the machine when the connection returns.
  const run = useMutation({ networkMode: "always", mutationFn: async (action: Pending) => {
    const { capability, command, params } = action;
    // A stop the screen learnt of makes it a new press: the old key would answer a start that the stop closed.
    const operation = idOf(action)({ binding: binding.id, capability, command, params, afterStop: action.afterStop });
    return capability === "control" ? sendStart(client, machine, () => send(action, operation)) : send(action, operation);
  }, onSuccess: (row, action) => { idOf(action)(null); if (action.capability === "control") check.reset(); done(action, row); } });
  // Its own mutation: a start that gets no answer never holds a stop back (screens-02b-r4 F4).
  const stop = useMutation({ networkMode: "always", mutationFn: (action: Pending) => {
    startId(null); // the stop ended every earlier start, so the next one is new too
    const starts = startsOf(client, machine); // also the jobs that other parts of the page sent (r6 F2)
    const before = starts.sent;
    return stopLast(() => sendStop(action), starts.onTheirWay, () => starts.sent === before, () => warn({ action }));
  },
    onSuccess: (row, action) => { stopFailed.current = null; done(action); check.follow(row, () => sendStop(action)); },
    onError: (error, action) => { stopFailed.current = { action, error }; if (left.current) warn({ action, error }); } });
  const confirm = (action: Pending) => { setPending(null); if (stops(action)) { stop.mutate(action); return; } if (action.capability === "control") check.moveOn(); run.mutate(action); };
  const control = binding.capabilities.includes("control");
  const door = binding.capabilities.includes("door.access");
  if (!control && !door) return null;
  // Starts only: nothing about a tag-out ever disables a stop.
  const held = control && Boolean(binding.tagged_out_since);
  const choices: Pending[] = control ? [
    { capability: "control", command: "pause", params: {}, label: controlLabel("pause") }, { capability: "control", command: "resume", params: {}, label: controlLabel("resume") },
    { capability: "control", command: "cancel", params: {}, label: controlLabel("cancel"), danger: true },
    { capability: "control", command: "power", params: { on: true }, label: t`Power on` }, { capability: "control", command: "power", params: { on: false }, label: t`Power off`, danger: true }] : [];
  const unlock: Pending = { capability: "door.access", command: "unlock", params: { seconds }, label: t`Unlock door` };
  return <div className="grid gap-2 border-t border-line pt-3">
    <div className="flex flex-wrap items-end gap-2" role="group" aria-label={t`Controls for ${name}`}>
      {choices.map(choice => <button key={choice.label} type="button" className="desk-button" disabled={disabled || (!stops(choice) && (held || run.isPending))} aria-describedby={held && !stops(choice) ? heldId : undefined}
        onClick={() => { setSent(""); if (choice.command === "pause") confirm(choice); else setPending(stops(choice) ? choice : { ...choice, afterStop: binding.last_stop_id }); }}>{choice.label}</button>)}
      {door ? <>
        <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Unlock for`}</span>
          <select className="desk-input min-h-11" value={seconds} onChange={event => setSeconds(Number(event.target.value))}>
            {UNLOCK_SECONDS.map(value => <option key={value} value={value}>{t`${value} seconds`}</option>)}</select></label>
        <button type="button" className="desk-button" disabled={disabled || run.isPending} onClick={() => { setSent(""); setPending(unlock); }}>{unlock.label}</button></> : null}
    </div>
    {held ? <TaggedOutNote id={heldId} /> : null}
    {stop.isError ? <StopFailed what="machine" error={stop.error} /> : check.state === "failed" ? <StopFailed what="machine" end={check.end} /> : null}
    {run.isError ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(run.error, run.variables?.label)}</p> : null}
    {sent || run.isPending || stop.isPending ? <LiveStatus className="text-sm text-muted">{check.state === "stopped" && !run.isPending && !stop.isPending && stop.variables ? t`${name} confirmed: ${ph({ actionLabel: stop.variables.label })}.` : sent || t`Sending…`}</LiveStatus> : null}
    <ConfirmDialog open={pending !== null} tone={pending?.danger ? "danger" : "default"}
      title={t`${ph({ pendingLabel: pending?.label ?? "" })}: ${name}?`} confirmLabel={pending?.label ?? t`Confirm`}
      message={pending?.command === "unlock" ? t`The door opens for ${seconds} seconds. This is recorded in the audit log with your name.`
        : pending?.danger ? t`This can stop work that is in progress. The command goes to the bridge and is recorded in the audit log with your name.`
          : t`The command goes to the bridge and is recorded in the audit log with your name.`}
      onConfirm={() => { if (pending) confirm(pending); }} onCancel={() => setPending(null)}>
      {pending?.capability === "control" && !stops(pending) ? <LastStopNote stop={binding} announce /> : null}
    </ConfirmDialog>
  </div>;
}
