import { ph, t } from "@lingui/core/macro";

import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { adapterErrorMessage } from "./adapterCopy";
import type { CommandEnd } from "./followCommand";
import type { StopState } from "./useStopCheck";

/** What the bridge said, or that it said nothing. */
const endText = ({ status, code }: CommandEnd) => status !== "failed" ? t`The bridge has not confirmed the stop.`
  : code ? t`The bridge answered that it could not do this (${code}).` : t`The bridge answered that it could not do this.`;

/** A stop that failed is a safety message: what may still be on, what to do now, then the reason (screens-02b-r2 F5). */
export function StopFailed({ what, error, end, button }: { what: "pointer" | "machine"; error?: unknown; /** The request arrived, but the bridge did not do it. */ end?: CommandEnd; /** The name of this screen's stop button. */ button?: string }) {
  return <div role="alert" className="grid gap-1 rounded-control border border-danger-line p-3 text-sm text-danger">
    <p className="font-semibold">{what === "pointer" ? t`The stop did not get through. The pointer may still be on.` : t`The stop did not get through. The machine may still be on.`}</p>
    <p>{what === "pointer" ? t`Do not look into the light. Press ${ph({ stopButton: button ?? t`Stop` })} again. If it stays on, switch the pointer off at the device.`
      : t`Go to the machine and check it. If it must stop now, use its own stop button or power switch.`}</p>
    <p>{end ? endText(end) : adapterErrorMessage(error)}</p>
  </div>;
}

/** A stop of a pointer: "sent" until the bridge confirms it (screens-02b-r5 F3). */
export function StopNotice({ check, button }: { check: StopState; button?: string }) {
  if (check.state === "failed") return <StopFailed what="pointer" end={check.end} button={button} />;
  return check.state ? <LiveStatus className="text-sm text-muted">{check.state === "sent" ? t`Stop sent.` : t`Stopped.`}</LiveStatus> : null;
}
