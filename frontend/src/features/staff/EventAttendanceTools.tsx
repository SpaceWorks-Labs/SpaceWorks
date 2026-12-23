import { t } from "@lingui/core/macro";
import { useState } from "react";
import { ConfirmDialog } from "../../components/ui";
import { useCorrectAttendance } from "./eventFeedbackApi";
import { useGenerateEventBadges } from "./eventsBadgeApi";
import { eventErrorText } from "./eventUi";
import { BoxArt } from "../../components/BoxSpinner";

export function EventAttendanceTools({ eventId, makerspaceId, registrationId, onCorrected }: {
  eventId: number; makerspaceId: number; registrationId: number; onCorrected: () => void;
}) {
  const correct = useCorrectAttendance(makerspaceId, eventId);
  const print = useGenerateEventBadges(eventId);
  // P5-F8: undoing a check-in sits beside Print at a busy door, so it asks first.
  const [confirming, setConfirming] = useState(false);
  return <div className="mt-3">
    <div className="flex flex-wrap gap-2">
      <button className="desk-button" type="button" disabled={print.isPending} onClick={() => print.mutate({
        registration_ids: [registrationId], include_attended: true,
      }, { onSuccess: (blob) => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a"); link.href = url; link.download = "attendee-badge.pdf"; link.click();
        URL.revokeObjectURL(url);
      } })}>{print.isPending ? <><BoxArt size={16} mono />{t`Preparing badge…`}</> : t`Print attended badge`}</button>
      <button className="desk-button-danger-outline" type="button" disabled={correct.isPending} onClick={() => { correct.reset(); setConfirming(true); }}>{t`Correct attendance`}</button>
    </div>
    <ConfirmDialog open={confirming} tone="danger" title={t`Undo this check-in?`}
      message={t`The guest is marked as not attended. Scan them again if they are at the door.`}
      confirmLabel={t`Undo check-in`} cancelLabel={t`Keep check-in`} pending={correct.isPending} error={correct.error}
      onCancel={() => setConfirming(false)}
      onConfirm={() => correct.mutate(registrationId, { onSuccess: () => { setConfirming(false); onCorrected(); } })} />
    {(correct.error && !confirming) || print.error ? <p className="mt-2 text-sm text-danger" role="alert">{eventErrorText(correct.error || print.error)}</p> : null}
  </div>;
}
