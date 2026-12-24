import { Pagination } from "./Pagination";

/** DRF `PageNumberPagination` page size, the standing convention for every list endpoint. */
const PAGE_SIZE = 24;

/**
 * Adapter from a DRF page (`count`/`next`) to the shared `Pagination`, so every hand-paged list
 * (member, public and staff) pages the same way. Hidden when everything fits on one page. Without a
 * `count` it shows "Page 3" with no total, and `next` says whether another page exists.
 */
export function PagePager({ page, setPage, count, next, disabled, pageSize = PAGE_SIZE }: {
  page: number; setPage: (page: number) => void;
  /** Always pass it: `undefined` only when the server gives no total, or people see "Page 1" without "of 5". */
  count: number | undefined; pageSize?: number; next?: string | null; disabled?: boolean;
}) {
  return <Pagination page={page} onChange={setPage} disabled={disabled}
    {...(count != null ? { count, pageSize, totalPages: Math.ceil(count / pageSize) } : { hasNext: Boolean(next) })} />;
}
