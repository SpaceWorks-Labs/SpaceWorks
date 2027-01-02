/**
 * What a screen still has running at a machine: a pointer light, an open camera or microphone. Signing out takes away
 * the right to stop it, so it is stopped first (screens-02b-r4 F6).
 */
const running = new Set<() => Promise<unknown> | undefined>();

/** `stop` answers undefined when nothing runs. Returns the way to take it back. */
export function stopBeforeSignOut(stop: () => Promise<unknown> | undefined) {
  running.add(stop);
  return () => { running.delete(stop); };
}

/** Sends every stop and waits for the answers, but never longer than a few seconds: a person must always get out. */
export async function sendStopsBeforeSignOut(limitMs = 3_000) {
  const stops = [...running].map(stop => stop()).filter(stop => stop !== undefined);
  if (!stops.length) return;
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([Promise.allSettled(stops), new Promise(resolve => { timer = setTimeout(resolve, limitMs); })]);
  clearTimeout(timer);
}
