import { useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchMe } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { onSessionCleared } from "../../lib/api/sessionContext";
import { getSessionGeneration, getSessionOwner } from "../../lib/api/sessionTokens";
import { restoreSession } from "../auth/sessionCheck";
import { ANONYMOUS_READER, readerFromUser } from "./helpAudience";
import type { HelpReader } from "./helpTypes";

/**
 * Who is reading the guide. The guide is public, so a signed-out visitor simply reads the
 * everyone sections; a session (restored from the refresh cookie, as a new console tab does)
 * adds the staff sections the person's actions call for. `platform` reads the superadmin's
 * separate session, which the console's Help links ask for with `?context=platform`.
 */
export function useHelpReader(platform: boolean): { reader: HelpReader; loading: boolean; retry?: () => void } {
  const context = platform ? "platform" : "person";
  const generation = useSyncExternalStore(onSessionCleared, () => getSessionGeneration(context), () => 0);
  const owner = getSessionOwner(context);
  const query = useQuery({
    queryKey: ["help", "reader", context, owner, generation],
    enabled: Boolean(owner) || generation === 0,
    queryFn: async () => {
      // Direct visits can restore the cookie on initial load. A cleared session
      // must show the public view immediately, even before logout finishes.
      if (!owner && !(await restoreSession(context))) return null;
      const user = await fetchMe(context).catch((error: unknown) => { if (isRetryable(error)) throw error; return null; });
      if (getSessionGeneration(context) !== generation || (owner && String(user?.id) !== owner)) return null;
      return user;
    },
    staleTime: 5 * 60_000,
    retry: false,
  });
  return { reader: query.data ? readerFromUser(query.data) : ANONYMOUS_READER, loading: query.isLoading,
    // An outage: the reader may be signed in, so the guide offers another try instead of "sign in".
    retry: query.isError ? () => { void query.refetch(); } : undefined };
}
