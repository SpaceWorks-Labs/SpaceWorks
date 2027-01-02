import { t } from "@lingui/core/macro";
import { useId } from "react";

import { printableAllowed } from "./sections";
import type { Question } from "./types";

/**
 * Parity O-B4: mark a membership join question so its answer may print on the member card, or an event's
 * registration question so it may print on attendee badges. Only a plain, non-sensitive answer qualifies (the server refuses the rest), so the box explains why it is
 * unavailable instead of disappearing.
 */
export function PrintableToggle({ question, badge = false, onChange }: { question: Question; badge?: boolean; onChange: (printable: boolean) => void }) {
  const hintId = useId();
  const allowed = printableAllowed(question);
  return <div className="grid gap-1">
    <label className="flex min-h-11 items-center gap-3 text-sm">
      <input type="checkbox" aria-describedby={hintId} disabled={!allowed} checked={allowed && Boolean(question.printable)}
        onChange={event => onChange(event.target.checked)} />{badge ? t`Can print on attendee badges` : t`Can print on the member card`}</label>
    <p id={hintId} className="text-xs text-muted">{allowed
      ? badge ? t`The badge template chooses which marked answers it shows. Multiple choices print joined with commas.`
        : t`The card design chooses which marked answers it shows. Multiple choices print joined with commas.`
      : question.sensitive ? badge ? t`Sensitive answers never print on a badge.` : t`Sensitive answers never print on a card.`
        : t`Only short text, paragraphs, numbers, dates, choices and yes/no answers can print.`}</p>
  </div>;
}
