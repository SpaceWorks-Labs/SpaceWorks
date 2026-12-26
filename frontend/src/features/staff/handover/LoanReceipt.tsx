import { ph, t } from "@lingui/core/macro";
import { formatZonedDateTime } from "../../../lib/format";
import type { Makerspace } from "../panels/shared";
import "./loanReceipt.css";

/** What the borrower takes home: who, what and when it is due. The heading lines are on screen already, so they show on paper only. */
export function LoanReceipt({ makerspace, title, borrower, at, lines, due, remark }: {
  makerspace: Makerspace; title: string; borrower: string; at: string; lines: string[]; due?: string | null; remark?: string;
}) {
  const dueText = due ? formatZonedDateTime(due, makerspace.timezone) : "";
  return <>
    <div className="loan-receipt grid gap-1">
      <div className="loan-receipt-paper-only"><p>{makerspace.name}</p><p>{title}</p><p>{`${borrower} · ${at}`}</p></div>
      {lines.map((line, index) => <p key={index} className="break-words">{line}</p>)}
      {dueText ? <p className="font-semibold">{t`Due back: ${ph({ planned: dueText })}`}</p> : null}
      {remark ? <p className="break-words">{remark}</p> : null}
    </div>
    <button type="button" className="desk-button" onClick={() => window.print()}>{t`Print receipt`}</button>
  </>;
}
