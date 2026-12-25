import { t } from "@lingui/core/macro";

import { StructuredApiError } from "./api/errors";
import { changedOnly, type Groups } from "./keepTyped";
import { readTypedNumber } from "./typedNumber";

/** The server writes an amount in full: a typed "75" that it gives back as "75.00" is not somebody else's change. */
const same = (left: unknown, right: unknown) => {
  if (JSON.stringify(left) === JSON.stringify(right)) return true;
  if (typeof left !== "string" || typeof right !== "string" || !`${left}${right}`.includes(".")) return false;
  const [one, other] = [left, right].map(value => readTypedNumber(value, 3, "en-US"));
  return one.state === "number" && other.state === "number" && one.value === other.value;
};

/** What a save hook takes: the changes, or the work that finds them, so its pending and error states cover the check too. */
export type SaveBody<T> = Partial<T> | (() => Promise<Partial<T>>);
export const saveBody = async <T extends object>(body: SaveBody<T>): Promise<Partial<T>> => typeof body === "function" ? body() : body;

/**
 * The changes to send for a form with fields that make one price or one rule together (screens-04-r4 F1).
 * A group is sent whole, so it would replace a colleague's change to its other part. An open page does not reload by
 * itself, so the record is read again first: when the group changed there, nothing is sent and the person is told.
 * That reading also reaches the form, so the next save is a decision to replace the other change.
 */
export async function groupedChanges<T extends object>(draft: T, loaded: T, groups: Groups<T>, reload: () => Promise<T>): Promise<Partial<T>> {
  const changes = changedOnly(draft, loaded, groups);
  const sent = groups.flat().filter(key => key in changes);
  if (!sent.length) return changes;
  const now = await reload();
  if (sent.some(key => !same(now[key], loaded[key]) && !same(now[key], draft[key]))) {
    throw new StructuredApiError(409, { code: "changed_elsewhere",
      detail: t`Not saved: someone else changed this while you were editing. Save again to replace their change with yours.` });
  }
  return changes;
}
