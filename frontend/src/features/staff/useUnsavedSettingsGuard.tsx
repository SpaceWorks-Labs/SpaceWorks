import { useCallback } from "react";

import { markPersonMove } from "../../lib/unsavedWork";

/**
 * For a settings menu, whose phone version is a select and not links. The editors register themselves with the leave
 * guard, which asks before the page changes; `canLeave` only says that the person made this move, because some settings
 * pages differ in `?section=` alone.
 */
export function useUnsavedSettingsGuard() {
  const canLeave = useCallback(() => { markPersonMove(); return true; }, []);
  return { canLeave };
}
