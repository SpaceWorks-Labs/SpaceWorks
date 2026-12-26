import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Callout, Field } from "../../../../../components/ui";
import { adapterErrorMessage } from "./adapterCopy";
import { AudioLive, AudioOptions } from "./AudioControls";
import { adaptersApi, RECORDING_DAYS, type AdapterSummary, type AdapterSwitches, type Watch, type WatchAudio } from "./adaptersApi";
import { useTargetLabel } from "./bindingTargets";
import { useEndOnLeave } from "./useEndOnLeave";
import { WatchViewer, type WatchTransport } from "./WatchViewer";
import { watchAnnouncement, watchClock } from "./watchAnnouncement";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { useOperationId } from "../../../eventProgramme/useOperationId";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

const isCamera = (caps: string[]) => caps.includes("media.snapshot") || caps.includes("media.stream");

/** A camera watch (child switch `machines.integrations.video`): five minutes, one audit row naming the viewer, the camera sends only while it is open. */
export function AdapterWatch({ makerspaceId, adapter, recordingEnabled, switches }: { makerspaceId: number; adapter: AdapterSummary; recordingEnabled: boolean; switches?: AdapterSwitches }) {
  const cameras = adapter.bindings.filter(row => isCamera(row.capabilities));
  const label = useTargetLabel(makerspaceId, cameras);
  const [bindingId, setBindingId] = useState("");
  const [reason, setReason] = useState("");
  const [record, setRecord] = useState(false);
  const [audio, setAudio] = useState<WatchAudio>({});
  const [muted, setMuted] = useState(false);
  const mic = useRef<MediaStreamTrack | null>(null);
  const [watch, setWatch] = useState<Watch | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [asked, setAsked] = useState("");
  useEffect(() => { if (!watch || watch.ended_at) return; const timer = window.setInterval(() => setNow(Date.now()), 1_000); return () => window.clearInterval(timer); }, [watch]);
  const camera = cameras.find(row => row.id === bindingId) ?? cameras.find(row => row.enabled) ?? cameras[0];
  const canStart = adapter.status === "active" && camera?.enabled === true;
  const starting = useRef(false);
  const snapshotOperation = useOperationId();
  const left = useEndOnLeave(watch, adaptersApi.endWatch);
  const start = useMutation({ networkMode: "always", mutationFn: (target: string) => adaptersApi.startWatch(target, reason.trim(), recordingEnabled && record, audio),
    onSuccess: row => { if (left.current) { void adaptersApi.endWatch(row.id).catch(() => undefined); return; } setNow(Date.now()); setWatch(row); setAsked(""); },
    onSettled: () => { starting.current = false; } });
  const still = useMutation({ networkMode: "always", mutationFn: (watchId: string) => adaptersApi.snapshot(watchId, snapshotOperation(watchId)),
    onSuccess: () => { snapshotOperation(null); setAsked(t`A fresh still was requested from the camera.`); } });
  const stop = useMutation({ networkMode: "always", mutationFn: () => adaptersApi.endWatch(watch!.id), onSuccess: row => { setWatch(row.ended_at ? row : { ...watch!, ended_at: new Date().toISOString() }); } });
  if (!cameras.length) return <p className="text-sm text-muted">{t`No camera is bound to this adapter.`}</p>;
  const remaining = watch && !watch.ended_at ? Math.max(0, Math.floor((new Date(watch.expires_at).getTime() - now) / 1_000)) : 0;
  const open = Boolean(watch && !watch.ended_at && remaining > 0);
  const error = start.error ?? still.error ?? stop.error;
  const clock = watchClock(remaining);
  const transport: WatchTransport | null = watch ? { poll: after => adaptersApi.poll(watch.id, after), signal: body => adaptersApi.signal(watch.id, body), frame: () => adaptersApi.frame(watch.id) } : null;
  return <div className="grid gap-4">
    <Callout size="inline" tone="warn" lead={t`Only while watching.`}
      body={t`The camera sends nothing until you start a watch. A watch lasts five minutes, and starting one is recorded in the audit log with your name.`} />
    {cameras.length > 1 ? <Field label={t`Camera`}><select className="desk-input" value={camera?.id ?? ""} disabled={open || start.isPending} onChange={event => setBindingId(event.target.value)}>
      {cameras.map(row => <option key={row.id} value={row.id}>{label(row.target_type, row.machine_id, row.target_id, row.external_ref)}</option>)}</select></Field> : null}
    {/* No live region around the panel: the countdown ticks every second. This line speaks at start, one minute left and close. */}
    <p role="status" className="sr-only">{watchAnnouncement(Boolean(watch && !watch.ended_at), remaining)}</p>
    {open && transport ? <div className="grid gap-3 rounded-2xl border border-line bg-panel p-4">
      <p className="title-section">{t`Watching`}</p>
      <p className="text-sm text-muted">{t`Closes in ${clock}`}{watch?.record ? ` · ${t`Recording`}` : ""}</p>
      <WatchViewer transport={transport} label={t`Camera view`} audio={watch?.talk ? "talk" : watch?.audio ? "listen" : "off"} muted={muted} mic={mic} />
      {watch?.audio ? <AudioLive watchId={watch.id} talk={Boolean(watch.talk)} muted={muted} onMute={setMuted} mic={mic} /> : null}
      {watch?.record ? <Callout size="inline" tone="danger" lead={t`This watch is being recorded.`} body={t`The recording is private to staff and deleted ${RECORDING_DAYS} days after the watch. Starting it is in the audit log.`} /> : null}
      {asked ? <LiveStatus className="text-sm text-muted">{asked}</LiveStatus> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" disabled={still.isPending} onClick={() => { if (watch) still.mutate(watch.id); }}>{t`Request a fresh still`}</button>
        <button type="button" className="desk-button-danger" disabled={stop.isPending} onClick={() => stop.mutate()}>{t`Stop watching`}</button></div>
    </div> : <form className="grid gap-3 rounded-2xl border border-line bg-panel p-4" onSubmit={event => {
      event.preventDefault();
      if (starting.current || !camera || !canStart) return;
      starting.current = true;
      start.mutate(camera.id);
    }}>
      <Field label={t`Why are you watching? (optional)`} hint={t`Kept with the audit entry.`}><input className="desk-input" maxLength={120} value={reason} onChange={event => setReason(event.target.value)} /></Field>
      <AudioOptions canListen={Boolean(switches?.audio && camera?.capabilities.includes("media.audio") && camera.capabilities.includes("media.stream"))} canTalk={Boolean(switches?.talk && camera?.capabilities.includes("media.talk"))}
        canRecord={Boolean(switches?.audioRecording)} record={recordingEnabled && record} value={audio} onChange={setAudio} />
      {recordingEnabled ? <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={record} onChange={event => setRecord(event.target.checked)} />
        <span><strong>{t`Also record this watch`}</strong><span className="block text-muted">{t`Off by default. A recording is private to staff, kept for ${RECORDING_DAYS} days, then deleted. Anyone in the frame is recorded, so tell them.`}</span></span></label> : null}
      {watch?.ended_at ? <LiveStatus className="text-sm text-muted">{t`The last watch has ended.`}</LiveStatus> : null}
      {!canStart ? <p className="text-sm text-muted">{t`Starting a watch requires an enabled camera on an active adapter.`}</p> : null}
      <button type="submit" className="desk-button-primary justify-self-start" disabled={!canStart || start.isPending}>{start.isPending ? <><BoxArt size={16} mono />{t`Starting…`}</> : record && recordingEnabled ? t`Start watching and recording` : t`Start watching`}</button>
    </form>}
    {error ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(error)}</p> : null}
  </div>;
}
