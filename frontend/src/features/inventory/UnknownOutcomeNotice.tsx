import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { statusStageLabel } from "../../components/ui/StatusStepper";
import { memberRequest } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { notifyOrdinary, type ordinaryEntry } from "./ordinaryRequestFence";

type HistoryRow = { id: number; status: string; created_at: string };

/** The last request may or may not have arrived. A new one waits until the member has looked at their history. */
export function UnknownOutcomeNotice({ scope, ordinary, makerspaceId, historyHref, admitted }: {
  scope: string; ordinary: ReturnType<typeof ordinaryEntry>; makerspaceId?: number; historyHref: string; admitted: () => boolean;
}) {
  const [history, setHistory] = useState<{ scope: string; rows: HistoryRow[] }>();
  const [failed, setFailed] = useState(false);
  const load = () => {
    if (!admitted() || !makerspaceId) return;
    setFailed(false);
    void memberRequest<{ results: HistoryRow[] }>(`/member/makerspaces/${makerspaceId}/borrowing-history?period=all&page=1`)
      .then((page) => { if (admitted()) setHistory({ scope, rows: page.results }); })
      .catch(() => setFailed(true));
  };
  const release = () => {
    if (!admitted() || ordinary.busy) return;
    ordinary.unknown = false;
    setHistory(undefined);
    notifyOrdinary(ordinary);
  };
  // aud-a11y-r2 F5: only the sentence and a short result are announced, never the history rows and their buttons.
  const loaded = history?.scope === scope ? history.rows.length : null;
  return <div className="mt-3 grid gap-2 text-sm">
    <LiveStatus className="text-ink">{t`The previous request may have been submitted. Review your borrowing history before making another.`}</LiveStatus>
    <LiveStatus className="sr-only">{loaded === null ? "" : plural(ph({ count: loaded }), { one: "# earlier request loaded.", other: "# earlier requests loaded." })}</LiveStatus>
    <button type="button" className="desk-button w-fit" onClick={load}>{t`Load my borrowing history`}</button>
    {failed ? <p className="text-danger" role="alert">{t`History is unavailable. Try again before starting another request.`}</p> : null}
    {history?.scope === scope ? <>
      {history.rows.length ? <ul className="grid gap-1">{history.rows.map((row) => <li key={row.id}>{t`Request #${ph({ id: row.id })}`} · {statusStageLabel(row.status)} · {formatDateTime(row.created_at)}</li>)}</ul>
        : <p className="text-muted">{t`No earlier requests found.`}</p>}
      <a className="desk-button w-fit" href={historyHref}>{t`Open full borrowing history`}</a>
      <button type="button" className="desk-button w-fit" onClick={release}>{t`I reviewed my history; start another request`}</button>
    </> : null}
  </div>;
}
