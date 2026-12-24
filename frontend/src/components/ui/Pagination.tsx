import { t } from "@lingui/core/macro";
import { useEffect, useRef } from "react";
import { useAnnouncedText } from "./EmptyState";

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
 * everything fits on one page. Pairs with `usePaginatedQuery`. After a page change the new page is read out and focus
 * stays on the pager, also when the used button is off at the end or the pager is gone while the page loads (screens-06-r2 F6).
 */
export function Pagination({ page, totalPages, hasNext = false, onChange, count, pageSize, disabled }: PaginationProps) {
  const nav = useRef<HTMLElement>(null);
  const used = useRef<{ from: number; button: "previous" | "next" } | null>(null);
  const start = useRef<number | null>(page);
  const hidden = totalPages === undefined ? page <= 1 && !hasNext : totalPages <= 1;
  const position = totalPages === undefined ? t`Page ${page}` : t`Page ${page} of ${totalPages}`;
  useAnnouncedText(() => {
    if (page !== start.current) start.current = null; // Moved once: from now on every page is read, the first one too.
    return hidden || start.current !== null ? "" : position;
  });
  useEffect(() => {
    if (!used.current || hidden || disabled || page === used.current.from) return;
    const { button } = used.current;
    used.current = null;
    const active = document.activeElement as HTMLButtonElement | null;
    const lost = !active || active === document.body || (nav.current?.contains(active) && active.disabled);
    if (!lost) return;
    const target = nav.current?.querySelector<HTMLButtonElement>(`[data-pager="${button}"]:enabled`) ?? nav.current?.querySelector<HTMLButtonElement>("button:enabled");
    target?.focus({ preventScroll: true });
  });
  if (hidden) return null;
  const go = (button: "previous" | "next", next: number) => { used.current = { from: page, button }; onChange(next); };
  const nextAvailable = totalPages === undefined ? hasNext : page < totalPages;

  const first = count != null && pageSize != null ? Math.min((page - 1) * pageSize + 1, count) : 0;
  const last = count != null && pageSize != null ? Math.min(page * pageSize, count) : 0;
  const rangeLabel = count != null && pageSize != null ? t`${first}–${last} of ${count}` : null;

  return (
    <nav ref={nav} aria-label={t`Pagination`} className="flex flex-wrap items-center justify-end gap-2 text-sm text-muted">
      {rangeLabel ? <span className="mr-auto">{rangeLabel}</span> : null}
      <button
        className="desk-button"
        type="button"
        disabled={disabled || page <= 1}
        data-pager="previous"
        onClick={() => go("previous", Math.max(1, page - 1))}
      >
        {t`Previous`}</button>
      <span>{position}</span>
      <button
        className="desk-button"
        type="button"
        disabled={disabled || !nextAvailable}
        data-pager="next"
        onClick={() => go("next", page + 1)}
      >
        {t`Next`}</button>
    </nav>
  );
}
