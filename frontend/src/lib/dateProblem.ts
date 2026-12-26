import { t } from "@lingui/core/macro";

import { unreadableDate } from "./format";

/** What to say at a date box whose text is no date; "" when it is empty or fine (space-clock-r6 F1). */
export function dateProblem(value: string): string {
  return unreadableDate(value) ? t`Enter a valid date` : "";
}
