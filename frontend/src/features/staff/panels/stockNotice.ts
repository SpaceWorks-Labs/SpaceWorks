import { ph, t } from "@lingui/core/macro";
import { toast, toastSession } from "../../../components/ui/toastStore";
import { LostStockAnswer } from "./lostStockAnswer";

/**
 * Tells a lost or refused stock change on whatever screen the person is on now (screens-02a-r5 F3). `session` is
 * `toastSession()` from before the request: after signing out, the next person is told nothing.
 */
export function tellStockElsewhere(error: unknown, name: string, session: number | undefined) {
  if (session !== toastSession()) return;
  // "Press again" holds only on the screen that still keeps the first counts.
  const message = !(error instanceof LostStockAnswer) ? t`The stock change for ${ph({ name })} was not saved. Open the item and try again.`
    : error.now ? error.message : t`The answer for ${ph({ name })} was lost, so your change may already be saved. Look at the stock before you enter it again.`;
  toast(message, { tone: "error" });
}
