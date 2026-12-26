import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { StructuredApiError } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";

/** Where a moved space went. Read as unknown until the API types name it. */
function movedOut(card: object): { server: string; fingerprint: string; date: string } | null {
  const told = "moved_out" in card ? card.moved_out : null;
  if (!told || typeof told !== "object") return null;
  const { server, fingerprint, moved_at: at } = told as Record<string, unknown>;
  return { server: String(server ?? ""), fingerprint: String(fingerprint ?? ""), date: typeof at === "string" ? formatDate(at) : "" };
}

/** The move as the card tells it, or as the server's refusal does when the space moved after this dialog was opened. A told
 *  move stays on screen: the next try clears the error, not the fact. `confirmed` is what a purge or a schedule sends. */
export function useMovedOut(card: object, error: unknown) {
  const told = movedOut(card) ?? (error instanceof StructuredApiError ? movedOut(error.body) : null);
  const [kept, setKept] = useState(told);
  const [checked, setChecked] = useState(false);
  if (told && !kept) setKept(told);
  const moved = told ?? kept;
  return { ready: !moved || checked, confirmed: moved && checked ? { confirm_moved: true } : {},
    notice: moved ? <MovedOutNotice moved={moved} checked={checked} onChange={setChecked} /> : null };
}

/** Said before anything that ends in deleting a moved space, with a box the person ticks. */
function MovedOutNotice({ moved, checked, onChange }: { moved: NonNullable<ReturnType<typeof movedOut>>; checked: boolean; onChange: (checked: boolean) => void }) {
  return <div className="grid gap-2 rounded-md border border-warn bg-warn-soft p-3 text-sm text-warn-ink">
    <p className="break-words">{t`This space moved to another server on ${ph({ date: moved.date })}: ${ph({ server: moved.server })}, fingerprint ${ph({ fingerprint: moved.fingerprint })}. First make sure that it is switched on there. Until then this may be the only complete copy.`}</p>
    <label className="flex min-h-11 items-start gap-2"><input type="checkbox" className="mt-1" checked={checked} onChange={event => onChange(event.target.checked)} />{t`The space is switched on there, or nobody needs it any more.`}</label>
  </div>;
}
