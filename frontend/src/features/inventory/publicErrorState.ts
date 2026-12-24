import { t } from "@lingui/core/macro";
import type { QueryState } from "../../components/ui/types";
import { StructuredApiError, isRetryable, isSurfaceOff } from "../../lib/api/errors";

type Surface = "bookings" | "events" | "machines" | "stats" | "makerspace";
type Copy = { surface: Surface; missing?: string };

// Whole sentences per surface, so a translator never has to inflect a borrowed noun.
function surfaceCopy(surface: Surface) {
  switch (surface) {
    case "bookings": return { off: t`Bookings aren't turned on at this makerspace.`, failed: t`Couldn't load bookings. Try again.` };
    case "events": return { off: t`Events aren't turned on at this makerspace.`, failed: t`Couldn't load events. Try again.` };
    case "machines": return { off: t`Machines aren't turned on at this makerspace.`, failed: t`Couldn't load machines. Try again.` };
    case "makerspace": return { off: t`This public page is unavailable.`, failed: t`Couldn't load this space. Try again.` };
    case "stats": return { off: t`Public stats aren't turned on at this makerspace.`, failed: t`Couldn't load public stats. Try again.` };
  }
}

/**
 * persona-fx-public r2 F10: a reason the server gives by CODE is kept, in the reader's language. Free server text
 * is not: it is English, and may say more than a guest should read. `space_suspended` and `space_read_only`
 * are already translated by `StructuredApiError` (lib/api/errors.ts `friendlyMessage`).
 */
export function knownReason(apiError: StructuredApiError | null): string {
  switch (apiError?.code) {
    case "space_paused": return t`This space is paused for now. Check back later.`;
    // persona-fx-public r3 F2: a space that is moving between servers refuses writes for a short while.
    case "tenant_migration_quiesced": return apiError.body.purpose === "backup" ? apiError.message : t`This space is being moved and accepts no changes for a short while. Try again later.`;
    case "space_suspended": case "space_read_only": return apiError.message;
    default: return "";
  }
}

/**
 * Public pages say *why* a load failed, as they did before the revamp, and offer Retry only where a
 * retry can help: a throttle or an outage can clear, a switched-off module or a missing page cannot.
 */
export function publicErrorState(error: unknown, { surface, missing }: Copy, onRetry: () => void): QueryState {
  const copy = surfaceCopy(surface);
  const apiError = error instanceof StructuredApiError ? error : null;
  if (apiError?.status === 429) return { status: "error", error: t`Please slow down. Too many requests were made; wait a moment and retry.`, onRetry };
  // A switched-off module answers a typed 404 (#183B): say so, not "not found".
  if (isSurfaceOff(error)) return { status: "error", error: copy.off };
  const reason = knownReason(apiError);
  if (reason) return { status: "error", error: reason };
  if (apiError?.status === 404) return { status: "error", error: missing ?? t`We couldn't find this makerspace. Check the link.` };
  // A refusal (403 and the like) is answered the same way again: explain it, no Retry (decision 588).
  // persona-fx-public r2 F10: translated copy only; the server's `detail` is English and may say too much.
  if (!isRetryable(error)) return { status: "error", error: t`This page isn't available.` };
  return { status: "error", error: copy.failed, onRetry };
}

/**
 * persona-fx-public r2 F8: translated copy for a refusal (not an outage), chosen by status. The server's own
 * sentence is never shown: it is English for unknown codes, and may say more than a guest should read.
 */
export function refusalText(error: unknown): string {
  const status = error instanceof StructuredApiError ? error.status : undefined;
  const reason = knownReason(error instanceof StructuredApiError ? error : null);
  if (reason) return reason;
  if (status === 429) return t`Please slow down. Too many requests were made; wait a moment and retry.`;
  if (status === 401) return t`Sign in to see this.`;
  if (status === 404) return t`We couldn't find this. It may have been removed.`;
  return t`This content is no longer available for your access.`;
}
