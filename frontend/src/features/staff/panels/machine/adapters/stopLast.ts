/** A start that gets no answer holds the last stop back no longer than this. */
const WAIT_MS = 4_000;

/**
 * Sends a stop now, and once more after every start that is still on its way, because such a start can reach the
 * server after the stop (screens-02b-r4 F4). A stop that fails is said at once.
 *
 * `stillWanted` is false once the person started something new. `failedLater` hears of a last stop that failed after
 * this function had already answered. The answer is the row of the last stop that was sent.
 */
export async function stopLast<T>(stop: () => Promise<T>, starts: Iterable<Promise<unknown>>, stillWanted: () => boolean, failedLater: () => void): Promise<Awaited<T>> {
  const onTheirWay = [...starts];
  const first = stop();
  if (!onTheirWay.length) return await first;
  let answered = false;
  const last = Promise.allSettled(onTheirWay).then(async () => stillWanted() ? { row: await stop() } : null);
  last.catch(() => { if (answered) failedLater(); });
  let row: Awaited<T> = await first;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const slow = await Promise.race([last.then(again => { if (again) row = again.row; return false; }), new Promise<boolean>(resolve => { timer = setTimeout(() => resolve(true), WAIT_MS); })]).finally(() => clearTimeout(timer));
  answered = true;
  if (slow && stillWanted()) row = await stop();
  return row;
}
