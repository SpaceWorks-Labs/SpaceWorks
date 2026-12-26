import { ph, t } from "@lingui/core/macro";
import { useRef } from "react";
import { toastSession } from "../../../components/ui/toastStore";
import { AlreadySavedError, SESSION_UNKNOWN, StructuredApiError } from "../../../lib/api/errors";
import { formatDateTime } from "../../../lib/format";
/** Keep identical retries idempotent after an ambiguous network failure. Memory only; no PII storage. */
export function useOperationId() {
  const attempt = useRef({ fingerprint: "", operation: "" });
  return (input: unknown) => {
    const fingerprint = JSON.stringify(input);
    if (attempt.current.fingerprint !== fingerprint) attempt.current = { fingerprint, operation: crypto.randomUUID() };
    return attempt.current.operation;
  };
}

type Sent = { operation: string; lost: boolean; body?: Promise<unknown> };
const unsettled = new Map<string, Sent>();

const mayBeSaved = () => t`Your change may already be saved. Look at the numbers before you go on. Pressing again with the same details does not book it twice; with other details it is a new change.`;

/**
 * The same promise for a change that must survive a closed dialog or a left screen (stock-once): the key is kept outside
 * the component, per session, `place` (one stock row, one ledger) and input, until the server clearly answered that very
 * change. The session number changes when somebody signs out and is never used again.
 *
 * What the person reads (stock-once-r2): after no answer or a 5xx, that the change may be saved. When the server says the
 * send was a repeat (`repeatIsError`), that nothing was booked now; the key is gone then, so pressing again is a new change.
 *
 * `prepare` makes what is sent (an uploaded receipt) once: a second send waits for the same upload, and a retry carries the
 * very same body for as long as the change may be saved. If it fails, nothing was sent.
 */
export async function sendOnce<T, Body = undefined>(place: string, input: unknown, send: (key: string, body: Body) => Promise<T>,
  prepare?: () => Promise<Body>): Promise<T> {
  const home = `${toastSession()}:${place}:${JSON.stringify(input)}`;
  const mine = unsettled.get(home) ?? { operation: crypto.randomUUID(), lost: false };
  const forget = () => { if (unsettled.get(home) === mine) unsettled.delete(home); };
  // Kept before the upload: the same change sent again meanwhile must find this key (money-once O1).
  unsettled.set(home, mine);
  let body: unknown;
  if (prepare) {
    const upload = mine.body ??= prepare();
    try {
      body = await upload;
    } catch (error) {
      if (mine.body === upload) mine.body = undefined;
      if (!mine.lost) forget();
      throw error;
    }
  }
  try {
    const result = await send(mine.operation, body as Body);
    forget();
    return result;
  } catch (error) {
    if (error instanceof AlreadySavedError) {
      forget();
      throw new Error(t`This change was already saved on ${ph({ time: formatDateTime(error.savedAt) })}. Nothing was booked now. If this is a new change, press again.`);
    }
    const answered = error instanceof StructuredApiError;
    if (answered && (error.status < 500 || error.code === SESSION_UNKNOWN)) {
      // While an earlier send may be saved, its key and its body belong together (money-once O2).
      if (!mine.lost) {
        forget();
        mine.body = undefined;
      }
      throw error;
    }
    mine.lost = true;
    // Another send of the same change may have been answered meanwhile and dropped the key: this one is open again.
    if (!unsettled.has(home)) unsettled.set(home, mine);
    throw new Error(answered ? `${error.message} ${mayBeSaved()}` : mayBeSaved());
  }
}

/** For the request `sendOnce` makes: the key, and a repeat told apart from a booking. */
export const keyed = (key: string) => ({ headers: { "Idempotency-Key": key }, repeatIsError: true });
