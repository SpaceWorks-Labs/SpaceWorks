/**
 * A value as text to compare drafts by. NaN is what an emptied or unreadable number box holds (decision 2326), and plain
 * JSON writes it as null: a box made unreadable over a stored "no limit" then looked untouched, followed the server and
 * lost the mark that stops the save (line-web-04b r5). Here NaN is its own value.
 */
export const draftText = (value: unknown) => JSON.stringify(value, (_key, item: unknown) => typeof item === "number" && Number.isNaN(item) ? "\u0000NaN" : item);
const same = (left: unknown, right: unknown) => draftText(left) === draftText(right);

/**
 * The form values to show after a save, when someone kept typing while it ran (screens-04 L3).
 * A field that still holds what was sent takes the server's `answer`; a field typed after that keeps its text.
 */
export function keepTyped<T extends object>(current: T, sent: T, answer: T): T {
  const later = (Object.keys(current) as (keyof T)[]).filter(key => !same(current[key], sent[key]));
  return { ...answer, ...Object.fromEntries(later.map(key => [key, current[key]])) };
}

/** Fields that make one price or one rule together (an amount and its unit): one is never saved without the others (screens-04-r4 F1). */
export type Groups<T> = readonly (readonly (keyof T)[])[];

/** The fields that differ, each with the rest of its group. */
export function changedKeys<T extends object>(draft: T, loaded: T, groups: Groups<T> = []): Set<keyof T> {
  const own = (Object.keys(draft) as (keyof T)[]).filter(key => !same(draft[key], loaded[key]));
  return new Set([...own, ...groups.filter(group => group.some(key => own.includes(key))).flat()]);
}

/** Only the fields that differ from what was loaded, whole `groups` at a time: for a server that takes a partial save, so it
 *  never puts back a colleague's change. A form with groups sends `groupedChanges`, which also reads the record again first. */
export function changedOnly<T extends object>(draft: T, loaded: T, groups?: Groups<T>): Partial<T> {
  const keys = changedKeys(draft, loaded, groups);
  return Object.fromEntries(Object.entries(draft).filter(([key]) => keys.has(key as keyof T))) as Partial<T>;
}

export const isRecord = (value: unknown): value is object => typeof value === "object" && value !== null && !Array.isArray(value);

/** The same for a draft that is `null` while nothing is typed: back to `null`, or what was typed after `sent` left. */
export function draftAfterSave<T>(current: T | null, sent: T | null, answer?: T): T | null {
  if (current === null || same(current, sent)) return null;
  return isRecord(current) && isRecord(sent) && isRecord(answer) ? keepTyped<object>(current, sent, answer) as T : current;
}
