import { ph, t } from "@lingui/core/macro";

import { StructuredApiError } from "../../../../../lib/api/errors";
import type { AdapterCommand } from "./adaptersApi";
import { commandEnd } from "./followCommand";
import { dismissToast, toast } from "../../../../../components/ui/toastStore";

const open = new Map<string, number>();
type Failed = { /** One warning stays open for each. */ key: string; name: string; retry: () => Promise<unknown>; error?: unknown; /** Where the bridge's answer can be read; "Show on shelf" has none. */ adapterId?: string };

const pointerText = (name: string) => name
  ? t`The stop for ${name} did not get through, so the pointer may still be on. Do not look into the light. If it stays on, switch the pointer off at the device.`
  : t`The stop did not get through, so the pointer may still be on. Do not look into the light. If it stays on, switch the pointer off at the device.`;
const machineText = (name: string) => t`The stop for ${name} did not get through, so the machine may still be on. Go to the machine and check it. If it must stop now, use its own stop button or power switch.`;

/** A stop that failed after its screen was left. An error toast stays until someone closes it, on every next screen (screens-02b L3). */
export function warnStopFailed(what: "pointer" | "machine", { key, name, retry, error, adapterId }: Failed) {
  const id = `${what}:${key}`;
  const close = () => { const shown = open.get(id); if (shown !== undefined) dismissToast(shown); open.delete(id); };
  // Signed out: pressing again cannot work, so only the text is left (r4 F6).
  const signedOut = error instanceof StructuredApiError && error.status === 401;
  close();
  open.set(id, toast(what === "pointer" ? pointerText(name) : machineText(name), { tone: "error", action: signedOut ? undefined : { label: t`Stop again`,
    onClick: () => { close(); retry().then(row => { toast(what === "pointer" ? t`Stop sent.` : t`Stop sent to ${ph({ machineName: name })}.`); followStop(what, { key, name, retry, adapterId }, row); }, (again: unknown) => warnStopFailed(what, { key, name, retry, adapterId, error: again })); } } }));
}

/** Follows a stop whose screen is gone: only one that never arrived is worth a word (screens-02b-r5 F3). */
export function followStop(what: "pointer" | "machine", failed: Failed, row: unknown) {
  if (!failed.adapterId) return;
  void commandEnd(failed.adapterId, row as AdapterCommand).then(end => { if (end && end.status !== "succeeded") warnStopFailed(what, failed); });
}
