import { useRef } from "react";
import { toastSession } from "../../../components/ui/toastStore";
/** Keep identical retries idempotent after an ambiguous network failure. Memory only; no PII storage. */
export function useOperationId() {
  const attempt = useRef({ fingerprint: "", operation: "" });
  return (input: unknown) => {
    const fingerprint = JSON.stringify(input);
    if (attempt.current.fingerprint !== fingerprint) attempt.current = { fingerprint, operation: crypto.randomUUID() };
    return attempt.current.operation;
  };
}

type Sent = { operation: string; running: boolean };
const unsettled = new Map<string, Map<string, Sent>>();

/**
 * The same promise for a change that must survive a closed dialog or a left screen (stock-once): the key is kept outside
 * the component, per session and `place` (one stock row). The same input keeps its key until the server clearly accepted
 * a change there; after that the person has seen the new numbers, so the same amount again is a new change. The session
 * number changes when somebody signs out and is never used again.
 */
export async function sendOnce<T>(place: string, input: unknown, send: (key: string) => Promise<T>): Promise<T> {
  const home = `${toastSession()}:${place}`;
  const fingerprint = JSON.stringify(input);
  const sent = unsettled.get(home) ?? new Map<string, Sent>();
  unsettled.set(home, sent);
  const mine = sent.get(fingerprint) ?? { operation: crypto.randomUUID(), running: true };
  mine.running = true;
  sent.set(fingerprint, mine);
  try {
    const result = await send(mine.operation);
    // Drop this change and the lost ones before it. One that is still running, or was sent later, keeps its key.
    for (const [key, change] of [...sent]) {
      if (change === mine) { sent.delete(key); break; }
      if (!change.running) sent.delete(key);
    }
    return result;
  } catch (error) {
    mine.running = false;
    throw error;
  }
}
