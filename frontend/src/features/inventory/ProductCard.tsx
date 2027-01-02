import { ph, t } from "@lingui/core/macro";
import { AvailabilityBadge } from "./AvailabilityBadge";
import { ExpectedBack } from "./ExpectedBack";
import type { Product } from "../../types/inventory";
import { Link } from "react-router-dom";

type ProductCardProps = {
  product: Product;
  quantity: number;
  onDecrement: () => void;
  onIncrement: () => void;
  onOpenDetails: () => void;
  detailUrl?: string;
  /** Decision 228a: with Events off an event-only item is simply not lendable. */
  eventsOn?: boolean;
  requestable?: boolean;
};

function isUnavailable(product: Product): boolean {
  return product.availability?.label === "Unavailable";
}

export function ProductCard({
  product,
  quantity,
  onDecrement,
  onIncrement,
  onOpenDetails,
  detailUrl,
  eventsOn = true,
  requestable = true,
}: ProductCardProps) {
  const disabled = isUnavailable(product);
  const idLabel = `ID: ${String(product.id).padStart(4, "0")}`;

  return (
    <article className="group flex h-full min-w-0 flex-col rounded-xl border border-line bg-panel">
      {/* A photo gets a 4:3 frame; an item without one gets a short initials band, not a tall empty panel. */}
      <button
        className={`relative w-full overflow-hidden rounded-t-xl border-b border-line bg-surface text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${product.image_url ? "aspect-[4/3]" : "h-24"}`}
        type="button"
        onClick={onOpenDetails}
      >
        <span className="sr-only">{t`Open details for ${ph({ productName: product.name })}`}</span>{" "}
        {product.image_url ? (
          <img
            src={product.image_url}
            alt=""
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <div className="bg-surface flex h-full w-full items-center px-4">
            <span aria-hidden="true" className="grid h-12 w-12 place-items-center rounded-control border border-line bg-panel font-display text-lg font-semibold uppercase text-muted">
              {product.name.slice(0, 2)}
            </span>
          </div>
        )}
        <span className="absolute right-2 top-2 max-w-[calc(100%-1rem)]"><AvailabilityBadge availability={product.availability} eventsOn={eventsOn} /></span>
      </button>

      <div className="flex flex-1 flex-col p-4">
        <h2 className="title-panel min-w-0 break-words">
          {detailUrl ? <Link className="inline-flex min-h-11 max-w-full break-words items-center text-left underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus" to={detailUrl}>{product.name}</Link> : <button
            className="min-h-11 break-words text-left underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            type="button"
            onClick={onOpenDetails}
          >
            {product.name}
          </button>}
        </h2>
        <p className="eyebrow mt-1">{idLabel}</p>
        <p className="mt-2 line-clamp-2 text-sm leading-6 text-muted">
          {product.description || t`No description provided.`}
        </p>
        <ExpectedBack product={product} className="mt-2" />
        {product.category_name ? (
          <div className="mt-3 flex flex-wrap gap-2">
            <span className="chip">{product.category_name}</span>
          </div>
        ) : null}

        <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-4">
          {product.event_only ? <p className="text-sm text-muted">{eventsOn ? t`Lent at events only` : t`Not available to borrow right now`}</p> : requestable ? <div className="flex items-center rounded-lg border border-line bg-bg">
            <button
              aria-label={t`Remove ${ph({ productName: product.name })}`}
              className="h-11 w-11 tabular-nums text-lg font-semibold text-ink transition hover:bg-surface hover:text-ink disabled:cursor-not-allowed disabled:text-muted"
              disabled={quantity === 0}
              type="button"
              onClick={onDecrement}
            >
              -
            </button>
            <span className="grid h-11 min-w-11 place-items-center border-x border-line px-2 tabular-nums text-sm font-semibold text-ink">
              {quantity}
            </span>
            <button
              aria-label={t`Add ${ph({ productName: product.name })}`}
              className="h-11 w-11 tabular-nums text-lg font-semibold text-ink transition hover:bg-surface hover:text-ink disabled:cursor-not-allowed disabled:text-muted"
              disabled={disabled}
              type="button"
              onClick={onIncrement}
            >
              +
            </button>
          </div> : null}
          <button
            className="inline-flex min-h-11 min-w-0 items-center break-words px-1 text-sm font-semibold text-brand-ink underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            type="button"
            onClick={onOpenDetails}
          >
            {detailUrl ? t`Quick view` : t`Details`}
          </button>
        </div>
      </div>
    </article>
  );
}
