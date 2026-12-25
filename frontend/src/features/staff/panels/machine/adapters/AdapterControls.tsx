import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog } from "../../../../../components/ui";
import { adapterErrorMessage, controlLabel } from "./adapterCopy";
import { adapterKeys, adaptersApi, type Binding } from "./adaptersApi";
import { StopFailed } from "./StopFailed";
import { warnStopFailed } from "./stopWarning";
import { useOperationId } from "../../../eventProgramme/useOperationId";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

type Pending = { capability: string; command: string; params: Record<string, unknown>; label: string; danger?: boolean };
/** Commands people use to make a machine stop. */
const stops = (action: Pending) => action.command === "pause" || action.command === "cancel" || (action.command === "power" && action.params.on === false);
const UNLOCK_SECONDS = [5, 10, 30, 60];

/** Pause, resume, cancel and power for a `control` target, and unlock for a door. Each asks first; the server audits it with the staff actor. */
export function AdapterControls({ makerspaceId, adapterId, binding, name, disabled }: {
  makerspaceId: number; adapterId: string; binding: Binding; name: string; disabled: boolean;
}) {
  const client = useQueryClient();
  const [pending, setPending] = useState<Pending | null>(null);
  const [sent, setSent] = useState("");
  const [seconds, setSeconds] = useState(10);
  // A lost answer to a start or an unlock is asked for again under the same key. A stop is a new command each time (screens-02b-r4 F2).
  const startId = useOperationId();
  const unlockId = useOperationId();
  const idOf = (action: Pending) => action.capability === "door.access" ? unlockId : startId;
  // A stop that failed is still said after this screen is left, also when the answer comes later (screens-02b L3).
  const stopFailed = useRef(false);
  const left = useRef(false);
  useEffect(() => { left.current = false; return () => { left.current = true; if (stopFailed.current) warnStopFailed("machine"); }; }, []);
  // "always": offline, a command must fail now, not wait and act on the machine when the connection returns.
  const run = useMutation({ networkMode: "always", mutationFn: (action: Pending) => {
    const { capability, command, params } = action;
    if (stops(action)) startId(null); // the stop ended every earlier start, so the next one is new too
    return adaptersApi.command(binding.id, capability, command, params, stops(action) ? crypto.randomUUID() : idOf(action)({ binding: binding.id, capability, command, params }));
  },
    onSuccess: (_row, action) => { stopFailed.current = false; if (!stops(action)) idOf(action)(null); setSent(t`${ph({ actionLabel: action.label })} sent to ${name}.`); setPending(null);
      void client.invalidateQueries({ queryKey: adapterKeys.commands(makerspaceId, adapterId) }); },
    onError: (_error, action) => { setPending(null); if (!stops(action)) return; stopFailed.current = true; if (left.current) warnStopFailed("machine"); } });
  const control = binding.capabilities.includes("control");
  const door = binding.capabilities.includes("door.access");
  if (!control && !door) return null;
  const choices: Pending[] = control ? [
    { capability: "control", command: "pause", params: {}, label: controlLabel("pause") }, { capability: "control", command: "resume", params: {}, label: controlLabel("resume") },
    { capability: "control", command: "cancel", params: {}, label: controlLabel("cancel"), danger: true },
    { capability: "control", command: "power", params: { on: true }, label: t`Power on` }, { capability: "control", command: "power", params: { on: false }, label: t`Power off`, danger: true }] : [];
  const unlock: Pending = { capability: "door.access", command: "unlock", params: { seconds }, label: t`Unlock door` };
  return <div className="grid gap-2 border-t border-line pt-3">
    <div className="flex flex-wrap items-end gap-2" role="group" aria-label={t`Controls for ${name}`}>
      {choices.map(choice => <button key={choice.label} type="button" className="desk-button" disabled={disabled || run.isPending}
        onClick={() => { setSent(""); setPending(choice); }}>{choice.label}</button>)}
      {door ? <>
        <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Unlock for`}</span>
          <select className="desk-input min-h-11" value={seconds} onChange={event => setSeconds(Number(event.target.value))}>
            {UNLOCK_SECONDS.map(value => <option key={value} value={value}>{t`${value} seconds`}</option>)}</select></label>
        <button type="button" className="desk-button" disabled={disabled || run.isPending} onClick={() => { setSent(""); setPending(unlock); }}>{unlock.label}</button></> : null}
    </div>
    {run.isError ? stops(run.variables) ? <StopFailed what="machine" error={run.error} /> : <p role="alert" className="text-sm text-danger">{adapterErrorMessage(run.error)}</p> : null}
    {sent ? <LiveStatus className="text-sm text-muted">{sent}</LiveStatus> : null}
    <ConfirmDialog open={pending !== null} tone={pending?.danger ? "danger" : "default"} pending={run.isPending}
      title={t`${ph({ pendingLabel: pending?.label ?? "" })}: ${name}?`} confirmLabel={pending?.label ?? t`Confirm`}
      message={pending?.command === "unlock" ? t`The door opens for ${seconds} seconds. This is recorded in the audit log with your name.`
        : pending?.danger ? t`This can stop work that is in progress. The command goes to the bridge and is recorded in the audit log with your name.`
          : t`The command goes to the bridge and is recorded in the audit log with your name.`}
      onConfirm={() => { if (pending) run.mutate(pending); }} onCancel={() => setPending(null)} />
  </div>;
}
