import { formatLocale } from "../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { staffRequest } from "../../lib/api";
import { evidenceErrorText } from "../staff/evidenceUi";
import type { RecoveryReplay } from "./useKioskReplays";
import { replayGuidance, replayResolutionLabel } from "./replayRecoveryGuidance";
import { BoxArt } from "../../components/BoxSpinner";

function meanwhileLine(entry: NonNullable<RecoveryReplay["recorded_meanwhile"]>[number]) {
  const when = new Date(entry.recorded_at).toLocaleString(formatLocale());
  const who = entry.recorded_by;
  const count = entry.quantity;
  return count === null
    ? t({ id: "offline423.entry", message: `${when}: a return, recorded by ${who}` })
    : t({ id: "offline423.entry_count", message: `${when}: ${plural(count, { one: "# item", other: "# items" })}, recorded by ${who}` });
}

export function KioskReplayDetail({ row }: { row: RecoveryReplay }) {
  const [error, setError] = useState<string | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  async function preview() {
    setError(null); setUrl(null); setPending(true);
    try { setUrl((await staffRequest<{ url: string }>(`/admin/evidence/${row.evidence_id}`)).url); }
    catch (failure) { setError(evidenceErrorText(failure)); }
    finally { setPending(false); }
  }
  return <div className="grid gap-2 text-sm">
    <p className="[overflow-wrap:anywhere]">{row.failure_detail}</p>
    <p className="text-xs text-muted">{t`Reference: ${ph({ failureCode: row.failure_code })}`}</p>
    <p>{replayGuidance(row.failure_code)}</p>
    {row.recorded_meanwhile?.length ? <ul className="grid gap-1" aria-label={t({ id: "offline423.recorded_list", message: "Recorded while this was waiting" })}>
      {row.recorded_meanwhile.map(entry => <li key={entry.recorded_at}>{meanwhileLine(entry)}</li>)}
    </ul> : null}
    <p>{row.station_name} · {row.operator_display} · {new Date(row.completed_at).toLocaleString(formatLocale())}</p>
    <p className="break-all">{t`Aggregate ${ph({ aggregateId: row.aggregate_id })} · sequence ${ph({ sequence: row.sequence })}`}</p>
    {row.recovery_request_id ? <p>{t`Request #${ph({ recoveryRequestId: row.recovery_request_id })}`}</p> : null}
    {row.recovery_loan_id ? <p>{t`Direct loan #${ph({ recoveryLoanId: row.recovery_loan_id })}`}</p> : null}
    {row.predecessor_id ? <p className="break-all">{t`Predecessor ${ph({ predecessorId: row.predecessor_id })} · `}{row.predecessor_state}</p> : null}
    <p className="text-muted">{t`Recovery retained until at least ${ph({ retainedUntil: new Date(row.retained_until).toLocaleString(formatLocale()) })}. Evidence has its own retention policy.`}</p>
    {row.evidence_id && row.can_view_evidence ? <button type="button" className="desk-button-brand" disabled={pending} onClick={() => { void preview(); }}>{pending ? <><BoxArt size={16} mono />{t`Loading evidence…`}</> : t`Preview failed evidence`}</button> : null}
    {url ? <a className="desk-button-brand" href={url} target="_blank" rel="noopener noreferrer">{t`Open failed evidence photo`}</a> : null}
    {error ? <p role="alert" className="text-danger">{error}</p> : null}
    {row.resolution_code ? <p>{t`Resolved: ${ph({ replayResolutionLabel: replayResolutionLabel(row.resolution_code) })} · ${ph({ resolvedByDisplay: row.resolved_by_display ?? "" })}`}
      {row.replacement_command_id ? t` · replacement ${ph({ replacementCommandId: row.replacement_command_id })}` : ""}</p> : null}
  </div>;
}
