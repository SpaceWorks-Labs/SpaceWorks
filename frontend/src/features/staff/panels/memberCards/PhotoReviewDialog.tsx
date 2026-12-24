// JOIN-D (decision 12): staff look at a member-supplied card photo and approve it or reject it with a note.
// With the space's `cards.photo_approval` switch on, a photo the member supplies is withheld from every print until
// it is approved here. Rejecting deletes the photo and shows the member the note, so a note is required.
import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { ConfirmDialog, ErrorText, Field, Modal } from "../../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../../lib/api/errors";
import { staffRequest } from "../../../../lib/api";
import { requestsHubKeys } from "../../../requestsHub/requestsHubApi";
import type { MemberCard } from "./types";
import { LiveStatus } from "../../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

type PhotoToReview = { photo_review_state: string; photo_url: string | null };

const reviewPath = (cardId: number) => `/admin/member-cards/${cardId}/photo-review`;
export const photoReviewKey = (makerspaceId: number, cardId: number) => ["member-card-photo-review", makerspaceId, cardId] as const;

export function PhotoReviewDialog({ makerspaceId, card, onClose, onDecided }: {
  makerspaceId: number; card: MemberCard | null; onClose: () => void; onDecided: (decision: "approve" | "reject") => void;
}) {
  const client = useQueryClient();
  const [note, setNote] = useState("");
  useUnsavedWork(Boolean(card) && note !== "");
  const [rejecting, setRejecting] = useState(false);
  const [confirmReject, setConfirmReject] = useState(false);
  const deciding = useRef(false);
  useEffect(() => { setNote(""); setRejecting(false); setConfirmReject(false); }, [card?.id]);
  const photo = useQuery({
    queryKey: photoReviewKey(makerspaceId, card?.id ?? 0),
    queryFn: () => staffRequest<PhotoToReview>(reviewPath(card!.id)),
    enabled: Boolean(card), staleTime: 0, gcTime: 0,
  });
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") => staffRequest(reviewPath(card!.id), {
      method: "POST", body: JSON.stringify(decision === "reject" ? { decision, note: note.trim() } : { decision }) }),
    onSuccess: (_saved, decision) => {
      setConfirmReject(false);
      void client.invalidateQueries({ queryKey: ["member-cards", makerspaceId] });
      void client.invalidateQueries({ queryKey: requestsHubKeys.all(makerspaceId) });
      onDecided(decision);
    },
    onError: (error) => { if (!isRetryable(error)) setConfirmReject(false); },
    onSettled: () => { deciding.current = false; },
  });
  const errors = placeFieldErrors(decide.error, rejecting ? ["note"] : []);
  const name = card?.printed_name ?? "";
  const noteOk = note.trim().length >= 3;
  const canReview = !photo.isError && photo.data?.photo_review_state === "pending" && Boolean(photo.data.photo_url);
  function submit(decision: "approve" | "reject") {
    if (!canReview || deciding.current || (decision === "reject" && !noteOk)) return;
    deciding.current = true;
    decide.mutate(decision);
  }
  return <><Modal open={Boolean(card)} busy={decide.isPending} onClose={onClose} title={t`Review card photo`}
    footer={<div className="desk-actions flex flex-wrap justify-end gap-2">
      <button className="desk-button" type="button" disabled={decide.isPending} onClick={onClose}>{t`Close`}</button>
      {rejecting
        ? <button className="desk-button-danger-outline" type="button" disabled={decide.isPending || !canReview || !noteOk}
          onClick={() => { decide.reset(); setConfirmReject(true); }}>{t`Reject photo`}</button>
        : <>
          {canReview ? <button className="desk-button" type="button" disabled={decide.isPending} onClick={() => setRejecting(true)}>{t`Reject…`}</button> : null}
          <button className="desk-button-primary" type="button" disabled={decide.isPending || !canReview} onClick={() => submit("approve")}>{t`Approve photo`}</button>
        </>}
    </div>}>
    <p className="text-sm text-muted">{t`${name} sent this photo for their member card. It is not printed until you approve it.`}</p>
    {photo.isError ? <ErrorText message={photo.error.message}
      onRetry={isRetryable(photo.error) ? () => { void photo.refetch(); } : undefined} /> : photo.data?.photo_url
      ? <img src={photo.data.photo_url} alt={t`Photo for ${name}`} className="mt-3 max-h-80 rounded-lg border border-line object-contain" />
      : <LiveStatus className="mt-3 text-sm text-muted">{photo.isLoading ? t`Loading the photo…` : t`The photo could not be shown.`}</LiveStatus>}
    {rejecting ? <Field label={t`Why is it not accepted? The member sees this.`} className="mt-3" error={errors.on("note")}>
      <textarea className="desk-input" rows={3} maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} />
    </Field> : null}
    {!confirmReject && errors.general ? <ErrorText message={errors.general}
      onRetry={canReview && decide.variables === "approve" && isRetryable(decide.error) ? () => submit("approve") : undefined} /> : null}
  </Modal>
    <ConfirmDialog open={Boolean(card) && canReview && confirmReject} tone="danger" title={t`Reject this photo?`}
      message={t`This deletes the photo, and the member sees your note. This can't be undone.`}
      confirmLabel={decide.error ? t`Retry` : t`Reject photo`} pending={decide.isPending} error={decide.error}
      onCancel={() => { decide.reset(); setConfirmReject(false); }} onConfirm={() => submit("reject")} />
  </>;
}
