import { t } from "@lingui/core/macro";
export type PaginationProps = {
  page: number;
  /** Leave out when the server gives no total: the pager then says "Page 3" and `hasNext` drives Next. */
  totalPages?: number;
  hasNext?: boolean;
  onChange: (page: number) => void;
  /** Total row count, shown as context when provided. */
  count?: number;
  pageSize?: number;
  disabled?: boolean;
};

/**
 * Shared prev/next pager for server-paginated staff lists. Renders nothing when
 * everything fits on one page. Pairs with `usePaginatedQuery`.
 */
export function Pagination({ page, totalPages, hasNext = false, onChange, count, pageSize, disabled }: PaginationProps) {
  if (totalPages === undefined ? page <= 1 && !hasNext : totalPages <= 1) {
    return null;
  }
  const nextAvailable = totalPages === undefined ? hasNext : page < totalPages;

  const first = count != null && pageSize != null ? Math.min((page - 1) * pageSize + 1, count) : 0;
  const last = count != null && pageSize != null ? Math.min(page * pageSize, count) : 0;
  const rangeLabel = count != null && pageSize != null ? t`${first}–${last} of ${count}` : null;

  return (
    <nav aria-label={t`Pagination`} className="flex flex-wrap items-center justify-end gap-2 text-sm text-muted">
      {rangeLabel ? <span className="mr-auto">{rangeLabel}</span> : null}
      <button
        className="desk-button"
        type="button"
        disabled={disabled || page <= 1}
        onClick={() => onChange(Math.max(1, page - 1))}
      >
        {t`Previous`}</button>
      <span>
        {totalPages === undefined ? t`Page ${page}` : t`Page ${page} of ${totalPages}`}
      </span>
      <button
        className="desk-button"
        type="button"
        disabled={disabled || !nextAvailable}
        onClick={() => onChange(page + 1)}
      >
        {t`Next`}</button>
    </nav>
  );
}
