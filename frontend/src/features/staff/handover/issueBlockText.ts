import { t } from "@lingui/core/macro";

/** Why an accepted request cannot be handed out now, and who can fix it; shown in the list before the shelf. */
export function issueBlockText(reason: string) {
  const texts: Record<string, () => string> = {
    deposit_due: () => t`Can't hand out yet: the deposit is not paid.`,
    guest_pass: () => t`Can't hand out yet: the borrower's guest pass does not allow this.`,
    membership_required: () => t`Can't hand out yet: the borrower has no active membership. Someone who manages members can add or reactivate it.`,
    membership_paused: () => t`Can't hand out yet: the membership is paused. Someone who manages members can resume it.`,
    term_lapsed: () => t`Can't hand out yet: the membership term has ended. Someone who manages members can renew it.`,
    waiver_missing: () => t`Can't hand out yet: the borrower has to accept the current waiver, in the app or on paper at the desk.`,
    not_checked_in: () => t`Check the borrower in before handing out.`,
    minor_rules: () => t`Can't hand out yet: the rules for people under age are not met. Someone who manages members can check.`,
    not_eligible: () => t`Can't hand out: the borrower does not meet the lending rules for an item. Someone who manages members can check.`,
    item_archived: () => t`Can't hand out: an item was archived. Restore it or cancel the request.`,
    event_only: () => t`Can't hand out: an item is lent only through an event.`,
    borrower_blocked: () => t`Can't hand out: the borrower's account is restricted.`,
    overdue: () => t`Can't hand out yet: the borrower has an overdue loan.`,
    lending_rules: () => t`The borrower doesn't meet the lending rules. Someone who manages members can check.`,
    borrow_limit: () => t`Can't hand out: this would go over the loan limit.`,
  };
  return (texts[reason] ?? (() => t`This request can't be handed out right now.`))();
}
