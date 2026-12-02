// JOIN-D (decision 12): staff look at a member-supplied card photo and approve it or reject it with a note.
// With the space's `cards.photo_approval` switch on, a photo the member supplies is withheld from every print until
// it is approved here. Rejecting deletes the photo and shows the member the note, so a note is required.
import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { Field, Modal } from "../../../../components/ui";
import { staffRequest } from "../../../../lib/api";
import { requestsHubKeys } from "../../../requestsHub/requestsHubApi";
import type { MemberCard } from "./types";

type PhotoToReview = { photo_review_state: string; photo_url: string | null };

const reviewPath = (cardId: number) => `/admin/member-cards/${cardId}/photo-review`;
export const photoReviewKey = (makerspaceId: number, cardId: number) => ["member-card-photo-review", makerspaceId, cardId] as const;

export function PhotoReviewDialog({ makerspaceId, card, onClose, onDecided }: {
  makerspaceId: number; card: MemberCard | null; onClose: () => void; onDecided: (decision: "approve" | "reject") => void;
}) {
  const client = useQueryClient();
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  useEffect(() => { setNote(""); setRejecting(false); }, [card?.id]);
  const photo = useQuery({
    queryKey: photoReviewKey(makerspaceId, card?.id ?? 0),
    queryFn: () => staffRequest<PhotoToReview>(reviewPath(card!.id)),
    enabled: Boolean(card), staleTime: 0, gcTime: 0,
  });
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") => staffRequest(reviewPath(card!.id), {
      method: "POST", body: JSON.stringify(decision === "reject" ? { decision, note: note.trim() } : { decision }) }),
    onSuccess: (_saved, decision) => {
      void client.invalidateQueries({ queryKey: ["member-cards", makerspaceId] });
      void client.invalidateQueries({ queryKey: requestsHubKeys.all(makerspaceId) });
      onDecided(decision);
    },
  });
  const error = decide.error instanceof Error ? decide.error.message : undefined;
  const name = card?.printed_name ?? "";
  const noteOk = note.trim().length >= 3;
  return <Modal open={Boolean(card)} onClose={onClose} title={t`Review card photo`}
    footer={<div className="desk-actions flex flex-wrap justify-end gap-2">
      <button className="desk-button" type="button" disabled={decide.isPending} onClick={onClose}>{t`Close`}</button>
      {rejecting
        ? <button className="desk-button-danger-outline" type="button" disabled={decide.isPending || !noteOk} onClick={() => decide.mutate("reject")}>{t`Reject photo`}</button>
        : <>
          <button className="desk-button" type="button" disabled={decide.isPending} onClick={() => setRejecting(true)}>{t`Reject…`}</button>
          <button className="desk-button-primary" type="button" disabled={decide.isPending || !photo.data?.photo_url} onClick={() => decide.mutate("approve")}>{t`Approve photo`}</button>
        </>}
    </div>}>
    <p className="text-sm text-muted">{t`${name} sent this photo for their member card. It is not printed until you approve it.`}</p>
    {photo.data?.photo_url
      ? <img src={photo.data.photo_url} alt={t`Photo for ${name}`} className="mt-3 max-h-80 rounded-lg border border-line object-contain" />
      : <p className="mt-3 text-sm text-muted" role="status">{photo.isLoading ? t`Loading the photo…` : t`The photo could not be shown.`}</p>}
    {rejecting ? <Field label={t`Why is it not accepted? The member sees this.`} className="mt-3">
      <textarea className="desk-input" rows={3} maxLength={300} value={note} onChange={(event) => setNote(event.target.value)} />
    </Field> : null}
    {error ? <p className="mt-3 text-sm text-danger" role="alert">{error}</p> : null}
  </Modal>;
}
