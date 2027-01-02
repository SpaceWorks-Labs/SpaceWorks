import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import type { RequestCartItem } from "../../types/inventory";
import { ContactFields, type ContactDetails } from "./ContactFields";
import { useStatusAnnouncement } from "../../components/ui/EmptyState";
import { ActionControl } from "../../components/ui/ActionControl";

type BorrowRequestCardProps = {
  canSubmit: boolean;
  /** What is still missing, shown beside the button while it is off. */
  disabledReason?: string;
  items: RequestCartItem[];
  requestedFor: string;
  submitError?: string;
  submitPending: boolean;
  submitted: boolean;
  historyHref?: string;
  totalItems: number;
  onClear: () => void;
  onRequestedForChange: (value: string) => void;
  onSubmit: () => void;
  // Honeypot, carried by every other public form (booking, printing, events). A bot that
  // autofills it gets the server's decoy response instead of a real request.
  website?: string;
  onWebsiteChange?: (value: string) => void;
  // Present only for a makerspace without member accounts: the borrower has no account.
  contact?: ContactDetails;
  /** Extra request fields (the collection window), placed before the purpose. */
  extraFields?: ReactNode;
};

export function BorrowRequestCard({
  canSubmit,
  disabledReason,
  items,
  requestedFor,
  submitError,
  submitPending,
  submitted,
  historyHref,
  totalItems,
  onClear,
  onRequestedForChange,
  onSubmit,
  website = "",
  onWebsiteChange,
  contact,
  extraFields,
}: BorrowRequestCardProps) {
  const success = t`Request submitted`;
  const errorRole = useStatusAnnouncement(submitError);
  const successRole = useStatusAnnouncement(submitted ? success : undefined);
  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between gap-3">
        <h3 className="title-section min-w-0">
          {t`Selected equipment`}</h3>
        <span className="shrink-0 rounded-lg border border-brand bg-brand-soft px-3 py-1 text-sm font-semibold tabular-nums text-brand-ink">
          {totalItems}
        </span>
      </div>

      {items.length === 0 ? (
        <p className="mt-4 text-sm leading-6 text-muted">
          {contact
            ? t`Add public items from the inventory list, then give your name, phone and email to submit the request.`
            : t`Add public items from the inventory list, then submit the request with your signed-in member account.`}
        </p>
      ) : (
        <div className="mt-4 space-y-2">
          <div className="max-h-40 space-y-2 overflow-y-auto">
            {items.map((item) => (
              <div
                className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface px-3 py-2"
                key={item.productId}
              >
                <span className="min-w-0 break-words text-sm font-medium text-ink">{item.name}</span>
                <span className="shrink-0 tabular-nums text-sm text-muted">x{item.quantity}</span>
              </div>
            ))}
          </div>
          <button className="desk-button w-full" type="button" onClick={onClear}>
            {t`Clear selection`}</button>
        </div>
      )}

      <div className="mt-5 space-y-3">
        {contact ? <ContactFields contact={contact} /> : null}
        {extraFields}
        <label
          aria-hidden="true"
          className="absolute left-[-10000px] top-auto h-px w-px overflow-hidden"
        >
          {t`Website`}<input
            autoComplete="off"
            name="website"
            tabIndex={-1}
            value={website}
            onChange={(event) => onWebsiteChange?.(event.target.value)}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-semibold text-ink">
            {t`Request purpose`}</span>
          <textarea
            className="desk-input min-h-24 w-full resize-y"
            placeholder={t`What do you need these items for?`}
            maxLength={500}
            value={requestedFor}
            onChange={(event) => onRequestedForChange(event.target.value)}
          />
        </label>
        <ActionControl primary className="w-full" action={{ label: t`Submit request`, pending: submitPending, pendingLabel: t`Submitting...`,
          disabled: !canSubmit, disabledReason, onClick: onSubmit }} />
        {submitError ? <p role={errorRole ? "alert" : undefined} className="rounded-lg border border-danger-line bg-panel px-3 py-2 text-sm text-danger">{submitError}</p> : null}
        {submitted ? (
          <div role={successRole} className="rounded-xl border border-success bg-success px-3 py-2 text-on-success dark:bg-success-soft dark:text-success-ink">
            {historyHref ? <a href={historyHref} className="desk-button">{t`My requests`}</a> : null}
            <h3 className="title-section text-on-success dark:text-success-ink">{success}</h3>
            <p className="mt-1 text-sm">
              {contact
                ? t`Staff will contact you by email or phone about the request.`
                : t`Staff review it next. Follow it under Borrowing history in your member area.`}
            </p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
