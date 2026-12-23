import { t } from "@lingui/core/macro";
import { useState, type RefObject } from "react";
import { LiveStatus } from "./LiveStatus";

function torchSetting(track: MediaStreamTrack | undefined) {
  try { return Boolean((track?.getSettings?.() as (MediaTrackSettings & { torch?: boolean }) | undefined)?.torch); }
  catch { return false; }
}

/** Unsupported cameras simply omit torch; permission/capture flows stay usable. */
export function CameraTorch({ stream, ready }: { stream: RefObject<MediaStream | null>; ready: boolean }) {
  const track = ready ? stream.current?.getVideoTracks()[0] : undefined;
  const [selection, setSelection] = useState<{ track: MediaStreamTrack; on: boolean }>();
  const [error, setError] = useState("");
  const on = selection && selection.track === track ? selection.on : torchSetting(track);
  let supported = false;
  try { supported = Boolean((track?.getCapabilities?.() as MediaTrackCapabilities & { torch?: boolean } | undefined)?.torch); }
  catch { /* Some cameras expose the method but refuse capability reads. */ }
  if (!supported) return null;
  return <><button className="desk-button min-h-11" type="button" aria-pressed={on} onClick={async () => {
    try { await track!.applyConstraints({ advanced: [{ torch: !on } as MediaTrackConstraintSet] }); setSelection({ track: track!, on: !on }); setError(""); }
    catch { setError(t`Torch unavailable. Continue scanning in better light.`); }
  }}>{on ? t`Turn torch off` : t`Turn torch on`}</button>{error ? <LiveStatus>{error}</LiveStatus> : null}</>;
}
