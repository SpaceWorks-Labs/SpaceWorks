// Bulk card-photo upload, matched to holders by file name (decision 314 c addendum). Photos or a zip go up in
// small requests, the review list shows who each file matched, and nothing is attached until staff apply.
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, Modal } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { batchApi, UPLOAD_CHUNK, UPLOAD_CHUNK_BYTES, type Batch, type BatchItem, type BatchKind } from "./api";
import { PhotoBatchReview } from "./PhotoBatchReview";
import { BoxArt } from "../../components/BoxSpinner";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

const POLL_MS = 1500;
type Props = { open: boolean; makerspaceId: number; kind: BatchKind; eventId?: number | null; onClose: () => void; onDone?: (applied: number) => void };

/** Whole sentences with named counts and a CLDR plural for the photo noun (line-web-02-r2 F7, P1-F12). */
function applyingText({ applied_count, skipped_count, failed_count, file_count: total }: Batch) {
  const done = applied_count + skipped_count + failed_count;
  return t`Applying… ${done} of ${total} done.`;
}

function uploadedText({ done, total }: { done: number; total: number }) {
  return t`Uploaded ${done} of ${total}…`;
}

function doneText({ applied_count: attached, skipped_count: skipped, failed_count: failed }: Batch) {
  return plural(attached, {
    one: `Done: # photo attached, ${skipped} skipped, ${failed} failed.`,
    other: `Done: # photos attached, ${skipped} skipped, ${failed} failed.`,
  });
}

export function PhotoBatchDialog({ open, makerspaceId, kind, eventId = null, onClose, onDone }: Props) {
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const actionInFlight = useRef(false);
  const [consent, setConsent] = useState(false);
  const [batchId, setBatchId] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [erase, setErase] = useState(false);
  const key = ["card-photo-batch", makerspaceId, batchId] as const;
  const batch = useQuery({ queryKey: key, enabled: batchId !== null, retry: false, staleTime: Infinity, queryFn: () => batchApi.read(makerspaceId, batchId ?? 0),
    refetchInterval: (state) => state.state.data?.state === "applying" ? POLL_MS : false });
  const data = batch.data;
  const put = (next: Batch) => client.setQueryData(key, next);

  const upload = useMutation({ mutationFn: async (files: File[]) => {
    const id = batchId ?? (await batchApi.create(makerspaceId, { kind, event_id: eventId, holders_consented: consent, remove_backgrounds: false })).id;
    try {
      let last: Batch | null = null;
      // Chunks of at most 20 photos and 24 MB (a lone zip is sent by itself).
      for (let at = 0; at < files.length;) {
        setProgress({ done: at, total: files.length });
        let end = at, bytes = 0;
        while (end < files.length && end - at < UPLOAD_CHUNK && (end === at || bytes + files[end].size <= UPLOAD_CHUNK_BYTES)) bytes += files[end++].size;
        last = await batchApi.addFiles(makerspaceId, id, files.slice(at, end));
        at = end;
      }
      if (last) client.setQueryData(["card-photo-batch", makerspaceId, id], last);
    } finally {
      // Poll only after upload has settled. A partial read must not replace the completed upload.
      setBatchId(id);
    }
  }, onSettled: () => setProgress(null) });
  const choose = useMutation({ mutationFn: ({ item, body }: { item: BatchItem; body: { holder_id?: number | null; decision?: BatchItem["decision"] } }) =>
    batchApi.choose(makerspaceId, batchId ?? 0, item.id, body), onSuccess: put });
  const apply = useMutation({ mutationFn: () => batchApi.apply(makerspaceId, batchId ?? 0, data?.eraser_available ? erase : undefined), onSuccess: put });
  const cancel = useMutation({ mutationFn: (id: number) => batchApi.cancel(makerspaceId, id) });

  const onDoneRef = useRef(onDone);
  const completedBatch = useRef<number | null>(null);
  useEffect(() => { onDoneRef.current = onDone; }, [onDone]);
  useEffect(() => {
    if (data?.state !== "done" || completedBatch.current === data.id) return;
    completedBatch.current = data.id;
    onDoneRef.current?.(data.applied_count);
  }, [data?.id, data?.state, data?.applied_count]);
  // Applying runs on the server, so closing keeps the batch: polling goes on and `onDone` still refreshes the list.
  const leaveRunning = () => {
    onDoneRef.current?.(data?.applied_count ?? 0);
    onClose();
  };
  const finishClose = () => {
    actionInFlight.current = false;
    setBatchId(null); setConsent(false); setErase(false); setProgress(null);
    upload.reset(); choose.reset(); apply.reset(); cancel.reset();
    onClose();
  };
  const applying = data?.state === "applying";
  const busy = upload.isPending || choose.isPending || apply.isPending || cancel.isPending;
  const run = (start: (settled: () => void) => void) => {
    if (actionInFlight.current) return;
    actionInFlight.current = true;
    start(() => { actionInFlight.current = false; });
  };
  const close = () => {
    if (busy || actionInFlight.current) return;
    if (batchId !== null && (!data || data.state === "draft") && (!cancel.error || isRetryable(cancel.error))) {
      run((onSettled) => cancel.mutate(batchId, { onSuccess: finishClose, onSettled }));
    } else if (applying) leaveRunning();
    else finishClose();
  };
  const finished = data?.state === "done";
  const waiting = data ? data.items.filter((item) => item.decision === "apply" || item.decision === "replace").length : 0;
  const error = cancel.error ?? upload.error ?? choose.error ?? apply.error;

  return <Modal open={open} onClose={close} title={t`Upload many photos`} size="xl" busy={busy}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" className="desk-button min-h-11" disabled={busy} onClick={close}>{finished || applying ? t`Close` : t`Cancel`}</button>
      {data?.state === "draft" && !upload.isPending ? <button type="button" className="desk-button-primary min-h-11" disabled={busy || batch.isError || Boolean(upload.error) || waiting === 0}
        onClick={() => run((onSettled) => apply.mutate(undefined, { onSettled }))}>
        {plural(waiting, { one: "Apply # photo", other: "Apply # photos" })}</button> : null}</div>}>
    <div className="grid gap-3">
      {batchId === null || upload.isPending ? <>
        <p className="text-sm text-muted">{t`Choose photos or a zip. Each file is matched to a card by its name: the card number, then the email before the @, then the full name (any case, spaces, dashes or underscores). You review the matches before anything changes.`}</p>
        <label className="flex min-h-11 items-start gap-2 text-sm text-ink"><input type="checkbox" className="mt-0.5 h-5 w-5" checked={consent}
          onChange={(event) => setConsent(event.target.checked)} />
          <span>{t`The people in these photos agreed to them being stored privately and printed on their cards.`}</span></label>
        <input ref={input} type="file" multiple accept=".jpg,.jpeg,.png,.webp,.zip,image/jpeg,image/png,image/webp,application/zip"
          className="sr-only" aria-label={t`Photos or a zip of photos`} disabled={!consent || upload.isPending}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            if (consent && !busy && files.length) run((onSettled) => upload.mutate(files, { onSettled }));
            event.target.value = "";
          }} />
        <div><button type="button" className="desk-button-primary min-h-11" disabled={!consent || upload.isPending} onClick={() => input.current?.click()}>
          {upload.isPending ? <><BoxArt size={16} mono />{t`Uploading…`}</> : t`Choose photos or a zip`}</button></div>
        <p className="text-xs text-muted">{t`Up to 500 photos, 8 MB each. A zip may not contain another zip.`}</p>
      </> : null}
      {progress ? <LiveStatus aria-live="polite" className="text-sm text-muted">{uploadedText(progress)}</LiveStatus> : null}
      {batch.isLoading && !upload.isPending ? <LogoLoader size={48} className="min-h-16 py-3" /> : null}
      {batch.isError ? <ErrorBlock error={batch.error} onRetry={() => void batch.refetch()} /> : null}
      {data && !upload.isPending ? <>
        <LiveStatus aria-live="polite" className="text-sm text-ink">{applying ? applyingText(data)
          : finished ? doneText(data)
          : plural(ph({ fileCount: data.file_count }), { one: "# photo uploaded.", other: "# photos uploaded." })}</LiveStatus>
        {applying ? <p className="text-sm text-muted">{t`You can close this. Photos keep being added in the background.`}</p> : null}
        {data.state === "draft" && !upload.error ? <p className="text-sm text-muted">{t`Check the matches, then apply.`}</p> : null}
        {data.state === "draft" && data.eraser_available ? <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
          <input type="checkbox" className="h-5 w-5" checked={erase} onChange={(event) => setErase(event.target.checked)} />
          {t`Remove backgrounds after upload`}</label> : null}
        <PhotoBatchReview batch={data} disabled={data.state !== "draft" || busy || batch.isError || Boolean(upload.error)}
          onChoose={(item, body) => run((onSettled) => choose.mutate({ item, body }, { onSettled }))} />
      </> : null}
      <ErrorBlock error={error} />
      {upload.error && data?.state === "draft" ? <p className="text-sm text-ink">{t`Not every photo was uploaded, so nothing can be applied. Cancel, then choose the photos again. No card has changed.`}</p> : null}
    </div>
  </Modal>;
}
