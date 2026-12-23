import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { StatusPill, type Tone } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { isRetryable } from "../../../lib/api/errors";
import { formatNumber } from "../../../lib/format";

type Coverage = {
  attempt: number;
  chain_status: string;
  anchor_status: string;
  row_count: number;
  mac_valid_count: number;
  unattested_count: number;
  mac_invalid_count: number;
  mac_unavailable_count: number;
  unbatched_count: number;
  local_batch_verified_count: number;
  batch_invalid_count: number;
  batch_unavailable_count: number;
  externally_anchored_count: number;
};
export type VerificationRun = { id: number; state: string; terminal: boolean; coverage: Coverage };
type Accepted = { id: number; state: string; deduplicated: boolean; status_url: string };

const POLL_MS = 3000;
type Verdict = "in_progress" | "did_not_complete" | "problems" | "verified" | "partial";

export const verificationTones: Record<Verdict, Tone> = {
  in_progress: "warn",
  did_not_complete: "warn",
  problems: "danger",
  verified: "success",
  partial: "warn",
};

function verdictLabel(verdict: Verdict) {
  return {
    in_progress: t`Verification in progress…`,
    did_not_complete: t`Verification did not complete.`,
    problems: t`Integrity problems were found in this range.`,
    verified: t`All entries fully verified.`,
    partial: t`No invalid entries found; verification coverage is incomplete.`,
  }[verdict];
}

// Trust wording comes from the orthogonal coverage dimensions, never from the run state.
// "Fully verified" needs every row MAC-valid AND in a locally valid batch AND the chain
// valid AND the configured anchor confirming it; anything weaker says so.
export function verificationVerdict(run: VerificationRun): Verdict {
  if (!run.terminal) return "in_progress";
  if (run.state === "FAILED" || run.state === "TIMED_OUT") return "did_not_complete";
  const c = run.coverage;
  const invalid = c.mac_invalid_count + c.batch_invalid_count > 0
    || c.chain_status === "invalid" || c.anchor_status === "invalid";
  if (invalid) return "problems";
  const full = run.state === "SUCCEEDED" && c.row_count > 0 && c.mac_valid_count === c.row_count
    && !c.unattested_count && !c.mac_unavailable_count && !c.unbatched_count && !c.batch_unavailable_count
    && c.local_batch_verified_count === c.row_count && c.chain_status === "locally_verified"
    && c.anchor_status === "externally_anchored" && c.externally_anchored_count === c.row_count;
  return full ? "verified" : "partial";
}

function gaps(c: Coverage): string[] {
  const out: string[] = [];
  if (c.unattested_count) out.push(t`${ph({ unattestedCount: formatNumber(c.unattested_count) })} unattested`);
  if (c.mac_unavailable_count) out.push(t`${ph({ macUnavailableCount: formatNumber(c.mac_unavailable_count) })} MAC unavailable`);
  if (c.unbatched_count) out.push(t`${ph({ unbatchedCount: formatNumber(c.unbatched_count) })} not yet in a signed batch`);
  if (c.batch_unavailable_count) out.push(t`${ph({ batchUnavailableCount: formatNumber(c.batch_unavailable_count) })} batch unavailable`);
  if (c.chain_status === "unavailable" || c.chain_status === "pending") out.push(t`scope chain unavailable`);
  if (c.anchor_status === "not_configured") out.push(t`external anchor not configured`);
  if (c.anchor_status === "unavailable") out.push(t`external anchor unavailable`);
  return out;
}

function coverageStatusLabel(status: string) {
  const labels: Record<string, string> = {
    pending: t`Pending`,
    locally_verified: t`Locally verified`,
    externally_anchored: t`Externally anchored`,
    not_configured: t`Not configured`,
    invalid: t`Invalid`,
    unavailable: t`Unavailable`,
  };
  return Object.prototype.hasOwnProperty.call(labels, status) ? labels[status] : t`Unknown`;
}

export function AuditVerificationStatus({
  makerspaceId,
  params,
}: {
  makerspaceId: string;
  params: Record<string, string>;
}) {
  const queryClient = useQueryClient();
  const [accepted, setAccepted] = useState<Accepted | null>(null);
  const runId = accepted?.id ?? null;
  const base = `/admin/makerspace/${makerspaceId}/audit-verifications`;
  const start = useMutation({
    mutationFn: () => {
      const { makerspace: _ignored, ...body } = params;
      return staffRequest<Accepted>(base, { method: "POST", body: JSON.stringify(body) });
    },
    onSuccess: setAccepted,
  });
  const status = useQuery({
    queryKey: ["audit-verification", makerspaceId, runId],
    // The API returns a versioned relative URL; staffRequest already adds /api/v1.
    queryFn: () => staffRequest<VerificationRun>(accepted!.status_url.replace(/^\/api\/v1(?=\/)/, "")),
    enabled: runId !== null,
    // Poll only while non-terminal; unmounting the panel stops it with the query.
    // A refusal (no access, run gone) will not change by asking again; an outage may.
    refetchInterval: (query) => (query.state.data?.terminal || (query.state.error && !isRetryable(query.state.error)) ? false : POLL_MS),
  });
  const run = status.data;
  const finished = run?.terminal ?? false;
  const verdict = run ? verificationVerdict(run) : null;
  const coverageGaps = run?.terminal ? gaps(run.coverage) : [];
  useEffect(() => {
    // A finished run appended its own audit row: refresh the explorer list once.
    if (finished) void queryClient.invalidateQueries({ queryKey: ["audit"] });
  }, [finished, runId, queryClient]);
  return (
    <div className="mb-3 rounded-md border border-line bg-bg p-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <button
          className="desk-button"
          type="button"
          disabled={!makerspaceId || start.isPending || (accepted !== null && !run?.terminal && !(status.error && !isRetryable(status.error)))}
          onClick={() => start.mutate()}
        >
          {start.isPending ? <><BoxArt size={16} mono />{t`Starting verification…`}</> : t`Verify these entries`}
        </button>
        {!makerspaceId ? <span className="text-muted">{t`Choose one makerspace to verify.`}</span> : null}
        {accepted && status.isLoading ? <LogoLoader label={t`Loading verification status…`} size={48} className="min-h-16 py-3" /> : null}
        {verdict ? <StatusPill label={verdictLabel(verdict)} tone={verificationTones[verdict]} /> : null}
      </div>
      {start.error ? <p className="mt-2 text-danger">{start.error.message}</p> : null}
      {status.error ? (
        <p className="mt-2 text-danger">
          {status.error.message}{" "}
          {isRetryable(status.error) ? <button type="button" className="desk-button-ghost" disabled={status.isFetching} onClick={() => void status.refetch()}>{t`Retry status`}</button> : null}
        </p>
      ) : null}
      {coverageGaps.length ? (
        <p className="mt-2 text-muted">{t`Coverage gaps: ${ph({ coverageGaps: coverageGaps.join(", ") })}.`}</p>
      ) : null}
      {run?.terminal ? (
        <p className="mt-1 text-xs text-muted">
          {t`${plural(ph({ rowCount: run.coverage.row_count }), { one: "# row", other: "# rows" })} · ${ph({ macValidCount: formatNumber(run.coverage.mac_valid_count) })} MAC-valid · ${ph({ localBatchVerifiedCount: formatNumber(run.coverage.local_batch_verified_count) })} in a verified batch · chain ${ph({ coverageStatusLabel: coverageStatusLabel(run.coverage.chain_status) })} · anchor ${ph({ anchorStatus: coverageStatusLabel(run.coverage.anchor_status) })}`}
        </p>
      ) : null}
    </div>
  );
}
