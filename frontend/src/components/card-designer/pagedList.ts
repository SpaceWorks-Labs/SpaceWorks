// "Load more" over the standard `{count, next, previous, results}` page (line-web-01-r2): the asset library, the
// "Preview as" holders and the space templates ask for `?page=N` and append each page, so every row is reachable
// however many the space has. One infinite query per list; invalidating its key refetches the pages already shown.
import { hashKey, useInfiniteQuery } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import type { Paginated } from "../../lib/usePaginatedQuery";

export function pagePath(path: string, page: number) {
  return `${path}${path.includes("?") ? "&" : "?"}page=${page}`;
}

/** `key` identifies the list (filters included); `path` is the staff API route, which may already carry a query.
 *  `keepPrevious`: while only the key's LAST part (a search term) changes, the rows shown stay until the new answer
 *  lands; another list (another design or space) never shows through. */
export function usePagedList<T, Extra extends object = object>(key: readonly unknown[], path: string,
  options: { enabled?: boolean; staleTime?: number; keepPrevious?: boolean } = {}) {
  const query = useInfiniteQuery({
    queryKey: key, enabled: options.enabled ?? true, staleTime: options.staleTime, initialPageParam: 1,
    queryFn: ({ pageParam }) => staffRequest<Paginated<T> & Extra>(pagePath(path, pageParam)),
    getNextPageParam: (last, pages) => (last.next ? pages.length + 1 : undefined),
    placeholderData: (previous, previousQuery) => options.keepPrevious && previousQuery
      && hashKey(previousQuery.queryKey.slice(0, -1)) === hashKey(key.slice(0, -1)) ? previous : undefined,
  });
  const pages = query.data?.pages ?? [];
  return { ...query, pages, rows: pages.flatMap((page) => page.results), count: pages[0]?.count ?? 0 };
}
