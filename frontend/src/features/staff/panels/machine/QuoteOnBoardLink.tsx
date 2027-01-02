import { t } from "@lingui/core/macro";
import { Link } from "react-router-dom";

/** Decision 2138 (persona-fx-machines F6): quoting lives on the Queue board, so the Service queue points there. */
export function QuoteOnBoardLink({ href }: { href?: string }) {
  if (!href) return null;
  return <Link className="underline" to={href}>{t({ id: "machines.serviceQueue.quoteOnBoard", message: "Quote on the Queue board" })}</Link>;
}
