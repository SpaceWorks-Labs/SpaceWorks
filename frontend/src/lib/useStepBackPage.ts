import { useLayoutEffect, useRef } from "react";

import { StructuredApiError } from "./api/errors";

export type PagedQuery = {
  data?: { results: readonly unknown[] };
  error: unknown;
  isSuccess: boolean;
  isPlaceholderData?: boolean;
};

/**
 * The one rule for a page that no longer exists (screens-06 F5). Archiving, approving or deleting the last row of
 * page 2 makes the server answer 404 for that page, so the list goes back one page instead of stranding the person
 * on "This item doesn't exist". `usePaginatedQuery` and `ListLayout` already do this. Any other list with its own `useQuery` calls
 * `const leaving = useStepBackPage(query, page, setPage)` and hides its error while `leaving` is true.
 * When the page lives in the URL, pass a setter that REPLACES the history entry (`useUrlListState().replacePage`), so the
 * browser's Back button does not return to the page that is gone.
 * A stale link far past the end goes to page 1 after one missed step, not back page by page.
 */
export function useStepBackPage(query: PagedQuery, page: number, setPage: (page: number) => void): boolean {
  const gone = query.error instanceof StructuredApiError && query.error.status === 404
    && (query.error.code === "not_found" || !query.error.code);
  const empty = !query.error && query.isSuccess && !query.isPlaceholderData && query.data?.results?.length === 0;
  const leaving = page > 1 && (gone || empty);
  const steppedTo = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (!leaving) {
      if (query.isSuccess && !query.isPlaceholderData) steppedTo.current = null;
      return;
    }
    const target = steppedTo.current === page ? 1 : page - 1;
    steppedTo.current = target;
    setPage(target);
    // `setPage` is often an inline function; the page and the answer decide, not its identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leaving, page, query.isSuccess, query.isPlaceholderData]);
  return leaving;
}
