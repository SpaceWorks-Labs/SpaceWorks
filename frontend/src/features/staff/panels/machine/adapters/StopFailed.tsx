import { ph, t } from "@lingui/core/macro";

import { adapterErrorMessage } from "./adapterCopy";

/** A stop that failed is a safety message: what may still be on, what to do now, then the reason (screens-02b-r2 F5). */
export function StopFailed({ what, error, button }: { what: "pointer" | "machine"; error: unknown; /** The name of this screen's stop button. */ button?: string }) {
  return <div role="alert" className="grid gap-1 rounded-control border border-danger-line p-3 text-sm text-danger">
    <p className="font-semibold">{what === "pointer" ? t`The stop did not get through. The pointer may still be on.` : t`The stop did not get through. The machine may still be on.`}</p>
    <p>{what === "pointer" ? t`Do not look into the light. Press ${ph({ stopButton: button ?? t`Stop` })} again. If it stays on, switch the pointer off at the device.`
      : t`Go to the machine and check it. If it must stop now, use its own stop button or power switch.`}</p>
    <p>{adapterErrorMessage(error)}</p>
  </div>;
}
