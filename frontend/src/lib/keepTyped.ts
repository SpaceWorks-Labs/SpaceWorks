const same = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);

/**
 * The form values to show after a save, when someone kept typing while it ran (screens-04 L3).
 * A field that still holds what was sent takes the server's `answer`; a field typed after that keeps its text.
 */
export function keepTyped<T extends object>(current: T, sent: T, answer: T): T {
  const later = (Object.keys(current) as (keyof T)[]).filter(key => !same(current[key], sent[key]));
  return { ...answer, ...Object.fromEntries(later.map(key => [key, current[key]])) };
}

/** Only the fields that differ from what was loaded: for a server that takes a partial save, so it never puts back a colleague's change. */
export const changedOnly = <T extends object>(draft: T, loaded: T): Partial<T> =>
  Object.fromEntries(Object.entries(draft).filter(([key, value]) => !same(value, loaded[key as keyof T]))) as Partial<T>;

export const isRecord = (value: unknown): value is object => typeof value === "object" && value !== null && !Array.isArray(value);

/** The same for a draft that is `null` while nothing is typed: back to `null`, or what was typed after `sent` left. */
export function draftAfterSave<T>(current: T | null, sent: T | null, answer?: T): T | null {
  if (current === null || same(current, sent)) return null;
  return isRecord(current) && isRecord(sent) && isRecord(answer) ? keepTyped<object>(current, sent, answer) as T : current;
}
