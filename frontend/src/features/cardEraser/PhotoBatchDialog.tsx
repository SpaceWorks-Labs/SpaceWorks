// Bulk card-photo upload, matched to holders by file name (decision 314 c addendum). Photos or a zip go up in
// small requests, the review list shows who each file matched, and nothing is attached until staff apply.
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, Modal } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { batchApi, PHOTO_MAX_BYTES, UPLOAD_CHUNK, UPLOAD_CHUNK_BYTES, ZIP_MAX_BYTES, type Batch, type BatchItem, type BatchKind } from "./api";
import { PhotoBatchReview } from "./PhotoBatchReview";
import { BoxArt } from "../../components/BoxSpinner";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

const POLL_MS = 1500;
/** What is still to send after a failure; `stored` is the photo count the server last confirmed. */
type Pending = { id: number; files: File[]; at: number; stored: number };
const isZip = (file: File) => file.name.toLowerCase().endsWith(".zip");
// A photo over the size limit goes up empty: the server lists it as unreadable either way, and it fits a request.
const sendable = (file: File) => !isZip(file) && file.size > PHOTO_MAX_BYTES ? new File([], file.name, { type: file.type }) : file;
function chunkEnd(files: File[], at: number) {
  let end = at, bytes = 0;
  while (end < files.length && end - at < UPLOAD_CHUNK && (end === at || bytes + files[end].size <= UPLOAD_CHUNK_BYTES)) bytes += files[end++].size;
  return end;
}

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
  const pending = useRef<Pending | null>(null);
  const [zipTooLarge, setZipTooLarge] = useState(false);
  const [consent, setConsent] = useState(false);
  const [batchId, setBatchId] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [erase, setErase] = useState(false);
  const key = ["card-photo-batch", makerspaceId, batchId] as const;
  const batch = useQuery({ queryKey: key, enabled: batchId !== null, retry: false, staleTime: Infinity, queryFn: () => batchApi.read(makerspaceId, batchId ?? 0),
    refetchInterval: (state) => state.state.data?.state === "applying" ? POLL_MS : false });
  const data = batch.data;
  const put = (next: Batch) => client.setQueryData(key, next);

  // `null` sends what an earlier attempt left over.
  const upload = useMutation({ mutationFn: async (files: File[] | null) => {
    if (files) {
      const created = batchId ?? (await batchApi.create(makerspaceId, { kind, event_id: eventId, holders_consented: consent, remove_backgrounds: false })).id;
      pending.current = { id: created, files: files.map(sendable), at: 0, stored: 0 };
    }
    const job = pending.current;
    if (!job) return;
    try {
      let last: Batch | null = null;
      if (!files) {
        // The answer to the failed request may have been lost: if the server holds more, that request arrived.
        const now = await batchApi.read(makerspaceId, job.id);
        if (now.file_count > job.stored) { job.at = chunkEnd(job.files, job.at); job.stored = now.file_count; }
        last = now;
      }
      // Chunks of at most 20 photos and 9 MiB, one after the other (a lone zip is sent by itself).
      while (job.at < job.files.length) {
        setProgress({ done: job.at, total: job.files.length });
        const end = chunkEnd(job.files, job.at);
        last = await batchApi.addFiles(makerspaceId, job.id, job.files.slice(job.at, end));
        job.at = end;
        job.stored = last.file_count;
      }
      if (last) client.setQueryData(["card-photo-batch", makerspaceId, job.id], last);
      pending.current = null;
    } finally {
      // Poll only after upload has settled. A partial read must not replace the completed upload.
      setBatchId(job.id);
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
    setBatchId(null); setConsent(false); setErase(false); setProgress(null); setZipTooLarge(false); pending.current = null;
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
            const oversized = files.some((file) => isZip(file) && file.size > ZIP_MAX_BYTES);
            setZipTooLarge(oversized);
            if (!oversized && consent && !busy && files.length) run((onSettled) => upload.mutate(files, { onSettled }));
            event.target.value = "";
          }} />
        <div><button type="button" className="desk-button-primary min-h-11" disabled={!consent || upload.isPending} onClick={() => input.current?.click()}>
          {upload.isPending ? <><BoxArt size={16} mono />{t`Uploading…`}</> : t`Choose photos or a zip`}</button></div>
        <p className="text-xs text-muted">{t`Up to 500 photos, 8 MB each. A zip may not contain another zip.`}</p>
        {zipTooLarge ? <p role="alert" className="text-sm text-ink">{t`Unpack the zip and choose the photos themselves; they are sent one after the other.`}</p> : null}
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
      {upload.error && data?.state === "draft" ? <p className="text-sm text-ink">{t`Not every photo was uploaded, so nothing can be applied yet. Try again to send the rest, or cancel. No card has changed.`}</p> : null}
      {upload.error && !upload.isPending && data?.state === "draft" ? <div><button type="button" className="desk-button min-h-11" disabled={busy}
        onClick={() => run((onSettled) => upload.mutate(null, { onSettled }))}>{t`Try again`}</button></div> : null}
    </div>
  </Modal>;
}
