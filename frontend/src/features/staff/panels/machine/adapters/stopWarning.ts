import { t } from "@lingui/core/macro";

import { dismissToast, toast } from "../../../../../components/ui/toastStore";

const open = new Map<string, number>();

/** A stop that failed after its screen was left. An error toast stays until someone closes it, on every next screen (screens-02b L3). */
export function warnStopFailed(what: "pointer" | "machine", retry?: () => Promise<unknown>) {
  const close = () => { const id = open.get(what); if (id !== undefined) dismissToast(id); open.delete(what); };
  close();
  open.set(what, toast(what === "pointer"
    ? t`The stop did not get through, so the pointer may still be on. Do not look into the light. If it stays on, switch the pointer off at the device.`
    : t`The stop did not get through, so the machine may still be on. Go to the machine and check it. If it must stop now, use its own stop button or power switch.`,
  { tone: "error", action: retry && { label: t`Stop again`, onClick: () => { close(); retry().then(() => toast(t`Stopped.`), () => warnStopFailed(what, retry)); } } }));
}
