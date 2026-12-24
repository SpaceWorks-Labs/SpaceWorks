// Optional background clean-up of the card photo (SPEC §6, Q-I3). It runs on this server as a
// short job; the cleaned photo is only a candidate until the holder keeps it (the original is
// then deleted) or keeps the original. Hidden when the server has no clean-up model.
import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock } from "../../../components/ui";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { memberRequest } from "../../../lib/api";
import { cardPath, myCardsKey, type MyCard } from "./api";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type CleanupJob = { id: number; state: "queued" | "running" | "succeeded" | "failed" | "cancelled"; error_code?: string };
const POLL_MS = 1500;
const POLL_TRIES = 60;

export async function waitForJob(id: number, wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))) {
  let job = await memberRequest<CleanupJob>(`/member/card-jobs/${id}`);
  for (let tries = 0; tries < POLL_TRIES && (job.state === "queued" || job.state === "running"); tries += 1) {
    await wait(POLL_MS);
    job = await memberRequest<CleanupJob>(`/member/card-jobs/${id}`);
  }
  return job;
}

export function PhotoCleanup({ card }: { card: MyCard }) {
  const client = useQueryClient();
  const [candidate, setCandidate] = useState<{ job: number; url: string } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const submitting = useRef(false);
  const start = useMutation({ mutationFn: async () => {
    setDone(null);
    setStale(false);
    const queued = await memberRequest<CleanupJob>(`${cardPath(card)}/photo/cleanup`, { method: "POST" });
    const job = await waitForJob(queued.id);
    if (job.state !== "succeeded") throw new Error(t`The clean-up didn't finish. Your photo is unchanged; try again later.`);
    const { url } = await memberRequest<{ url: string }>(`/member/card-jobs/${job.id}/result`);
    setCandidate({ job: job.id, url });
  }, onSettled: () => { submitting.current = false; } });
  const decide = useMutation({ mutationFn: async (keep: boolean) => {
    if (!candidate) return;
    await memberRequest(`${cardPath(card)}/photo/${keep ? "accept" : "discard"}`, { method: "POST",
      body: JSON.stringify({ job_id: candidate.job }) });
    setConfirming(false);
    setCandidate(null);
    setDone(keep ? t`The cleaned photo is on your card now.` : t`You kept your original photo.`);
    await client.invalidateQueries({ queryKey: myCardsKey });
    await client.invalidateQueries({ queryKey: ["member", "card-image"] });
    await client.invalidateQueries({ queryKey: ["member", "card-face"] });
  }, onError: (error, keep) => {
    if (keep && error instanceof StructuredApiError && error.status === 409 && error.code === "card_photo_changed") {
      setConfirming(false);
      setCandidate(null);
      setStale(true);
      void client.invalidateQueries({ queryKey: myCardsKey });
    }
  }, onSettled: () => { submitting.current = false; } });
  const submitStart = () => {
    if (submitting.current || candidate) return;
    submitting.current = true;
    start.mutate();
  };
  const submitDecision = (keep: boolean) => {
    if (submitting.current || !candidate) return;
    submitting.current = true;
    decide.mutate(keep);
  };
  const refused = decide.error && !isRetryable(decide.error);
  const close = () => { decide.reset(); setConfirming(false); };
  if (!card.photo_set || !card.photo_cleanup_available) return null;
  return <div className="grid gap-2">
    <p className="text-sm text-ink">{t`Tidy the background: our server puts you on a plain white background. Nothing changes until you choose.`}</p>
    {!candidate ? <button type="button" className="desk-button-ghost min-h-11 w-fit" disabled={start.isPending || decide.isPending}
      onClick={submitStart}>{start.isPending ? <><BoxArt size={16} mono />{t`Cleaning up…`}</> : t`Clean up the background`}</button> : null}
    {candidate ? <div className="grid gap-2">
      <img src={candidate.url} alt={t`Your photo with a cleaned background`} className="h-40 w-auto max-w-full rounded-control border border-line bg-white object-contain" />
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button-primary min-h-11" disabled={decide.isPending} onClick={() => { decide.reset(); setConfirming(true); }}>
          {t`Use the cleaned photo`}</button>
        <button type="button" className="desk-button min-h-11" disabled={decide.isPending} onClick={() => submitDecision(false)}>
          {t`Keep my original`}</button>
      </div>
      <p className="text-xs text-muted">{t`Using the cleaned photo deletes the original.`}</p>
    </div> : null}
    <LiveStatus className="text-sm text-success-ink">{done ?? ""}</LiveStatus>
    <ErrorBlock error={start.error} onRetry={submitStart} />
    {stale ? <p role="alert" className="text-sm text-danger">{t`Your card photo changed. Start a new clean-up to use the current photo.`}</p>
      : !confirming && candidate ? <ErrorBlock error={decide.error} onRetry={() => submitDecision(false)} /> : null}
    <ConfirmDialog open={confirming} tone="danger" title={t`Use the cleaned photo?`}
      message={t`Using the cleaned photo deletes the original. This can\'t be undone.`}
      confirmLabel={refused ? t`Close` : decide.error ? t`Retry` : t`Use the cleaned photo`}
      pending={decide.isPending} error={decide.error} onCancel={close} onConfirm={() => {
        if (refused) close();
        else submitDecision(true);
      }} />
  </div>;
}
