// The per-card dialogs of the Cards tab (reissue, revoke with a required note, photo
// request) and the row-menu actions that need no dialog (downloads, email).
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ErrorBlock } from "../../../../components/ui";
import { toast } from "../../../../components/ui/toastStore";
import { DeskPrintDialog, type DeskPrintTarget } from "../../../cards/deskPrint/DeskPrintDialog";
import { useDeskPrintQueue } from "../../../cards/deskPrint/useDeskPrintQueue";
import { StaffPhotoDialog } from "../../../cards/StaffPhotoDialog";
import { useReissueCard, useRevokeCard } from "./api";
import { useDownloadCard, useEmailCard, useRequestPhoto } from "./apiCards";
import { PhotoRequestDialog, ReissueCardDialog, RevokeCardDialog } from "./CardDialogs";
import { PhotoReviewDialog } from "./PhotoReviewDialog";
import type { MemberCard, ReissueReason } from "./types";

const message = (error: unknown) => (error instanceof Error ? error.message : undefined);

export function useCardRowActions(makerspaceId: number, emailAvailable: boolean, deskPrint = false) {
  const [reissueTarget, setReissueTarget] = useState<MemberCard | null>(null);
  const [reissueReason, setReissueReason] = useState<ReissueReason>("lost");
  const [revokeTarget, setRevokeTarget] = useState<MemberCard | null>(null);
  const [revokeNote, setRevokeNote] = useState("");
  const [photoTarget, setPhotoTarget] = useState<MemberCard | null>(null);
  const [photoReason, setPhotoReason] = useState("");
  const [uploadTarget, setUploadTarget] = useState<MemberCard | null>(null);
  const [reviewTarget, setReviewTarget] = useState<MemberCard | null>(null);
  const [printing, setPrinting] = useState<DeskPrintTarget | null>(null);
  const queue = useDeskPrintQueue();
  const client = useQueryClient();
  const reissue = useReissueCard(makerspaceId);
  const revoke = useRevokeCard(makerspaceId);
  const download = useDownloadCard();
  const email = useEmailCard();
  const photo = useRequestPhoto(makerspaceId);

  const rowActions = (card: MemberCard) => [
    ...(deskPrint ? [{ label: t`Print at desk`, onClick: () => setPrinting({ id: `member:${card.id}`,
      label: `${card.printed_name} ${card.number_display || card.card_number}`, facePath: `/admin/member-cards/${card.id}/print-face` }) }] : []),
    { label: t`Download PDF`, onClick: () => download.mutate({ card, format: "pdf" }) },
    { label: t`Download PNG`, onClick: () => download.mutate({ card, format: "png" }) },
    ...(emailAvailable ? [{ label: t`Email card`, onClick: () => email.mutate(card, {
      onSuccess: () => toast(t`Card emailed to ${ph({ printedName: card.printed_name })}.`, { tone: "success" }),
      onError: (error) => toast(message(error) ?? t`The card couldn't be emailed.`, { tone: "error" }),
    }) }] : []),
    ...(card.photo_review_state === "pending" ? [{ label: t`Review photo`, onClick: () => setReviewTarget(card) }] : []),
    { label: t`Take or upload photo`, confirms: true, onClick: () => setUploadTarget(card) },
    { label: t`Request new photo`, confirms: true, onClick: () => { photo.reset(); setPhotoReason(""); setPhotoTarget(card); } },
  ];

  const dialogs = <>
    <DeskPrintDialog target={printing} queue={queue} onClose={() => setPrinting(null)}
      onPrinted={() => void client.invalidateQueries({ queryKey: ["member-cards", makerspaceId] })} />
    {download.error ? <ErrorBlock error={download.error} /> : null}
    <ReissueCardDialog card={reissueTarget} reason={reissueReason} pending={reissue.isPending} error={message(reissue.error)}
      onReasonChange={setReissueReason} onClose={() => setReissueTarget(null)}
      onSubmit={() => reissueTarget && reissue.mutate({ cardId: reissueTarget.id, reason: reissueReason },
        { onSuccess: () => setReissueTarget(null) })} />
    <RevokeCardDialog card={revokeTarget} note={revokeNote} pending={revoke.isPending} error={message(revoke.error)}
      onNoteChange={setRevokeNote} onClose={() => setRevokeTarget(null)}
      onSubmit={() => revokeTarget && revoke.mutate({ cardId: revokeTarget.id, note: revokeNote.trim() },
        { onSuccess: () => setRevokeTarget(null) })} />
    <PhotoRequestDialog card={photoTarget} reason={photoReason} pending={photo.isPending} error={message(photo.error)}
      onReasonChange={setPhotoReason} onClose={() => setPhotoTarget(null)}
      onSubmit={() => photoTarget && photo.mutate({ card: photoTarget, reason: photoReason.trim() },
        { onSuccess: () => { setPhotoTarget(null); toast(t`Photo update requested.`, { tone: "success" }); } })} />
    <PhotoReviewDialog makerspaceId={makerspaceId} card={reviewTarget} onClose={() => setReviewTarget(null)}
      onDecided={(decision) => {
        toast(decision === "approve" ? t`Photo approved.` : t`Photo rejected.`, { tone: "success" });
        setReviewTarget(null);
      }} />
    <StaffPhotoDialog holderName={uploadTarget?.printed_name ?? null} photoPath={`/admin/member-cards/${uploadTarget?.id}/photo`} photoSet={uploadTarget?.photo_set}
      onClose={() => setUploadTarget(null)} onSaved={() => {
        toast(t`Photo saved for ${ph({ printedName: String(uploadTarget?.printed_name) })}.`, { tone: "success" });
        setUploadTarget(null);
        void client.invalidateQueries({ queryKey: ["member-cards", makerspaceId] });
      }} />
  </>;

  return {
    rowActions, dialogs,
    /** "Print selected at desk": one card per page for the ticked cards, through the same face fetch (so prints are counted). */
    printSelected: (cards: MemberCard[]) => setPrinting({ id: `member-batch:${cards.map((card) => card.id).join(",")}`,
      label: plural(ph({ cardsCount: cards.length }), { one: "# member card", other: "# member cards" }),
      facePaths: cards.map((card) => `/admin/member-cards/${card.id}/print-face`) }),
    // A dialog starts clean for each card: the last card's refusal must not greet the next one (screens-02b F10).
    onReissue: (card: MemberCard) => { reissue.reset(); setReissueReason("lost"); setReissueTarget(card); },
    onRevoke: (card: MemberCard) => { revoke.reset(); setRevokeNote(""); setRevokeTarget(card); },
  };
}
