import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "./ActionDialog";
import { MovedOutNotice, movedOut } from "./MovedOutNotice";
import { useSpaceAction, type HealthCard, type ScheduleBody } from "./spacesApi";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";
import { ConfirmWordInput } from "../../../components/ui/ConfirmWordInput";

/**
 * An active space is archived on a chosen date and purged `grace` days later. An archived space
 * has no archive date to choose: its purge falls due `grace` days from now. Every schedule ends in
 * a purge, so the slug is typed out to confirm, as in PurgeDialog.
 */
export function ScheduleDialog({ card, onClose }: { card: HealthCard; onClose: () => void }) {
  const archived = card.archived_at !== null;
  const [archiveOn, setArchiveOn] = useState("");
  const [grace, setGrace] = useState("90");
  const [note, setNote] = useState("");
  const [slug, setSlug] = useState("");
  const [runsThere, setRunsThere] = useState(false);
  const moved = movedOut(card);
  const mutation = useSpaceAction(card.id, "schedule", () => { toast(archived ? t`Purge scheduled.` : t`Archive and purge scheduled.`); onClose(); });
  const { value: graceDays, error: graceProblem } = parseIntegerDraft(grace, 1, 3650);
  const when = archiveOn ? new Date(archiveOn) : null;
  const dateOk = archived || (when !== null && !Number.isNaN(when.getTime()) && when.getTime() > Date.now());
  const canSubmit = dateOk && graceDays !== null && note.length <= 500 && slug.trim() === card.slug && (!moved || runsThere);
  return <ActionDialog title={archived ? t`Schedule the purge` : t`Schedule archive & purge`} tone="danger"
    confirmLabel={archived ? t`Schedule purge` : t`Schedule`} pending={mutation.isPending} error={mutation.error} canSubmit={canSubmit}
    message={archived
      ? t`${ph({ cardName: card.name })} is archived. Its data is deleted for good when the grace period ends. You can cancel the schedule until then.`
      : t`${ph({ cardName: card.name })} is archived on the date you choose and its data is deleted for good when the grace period after that ends. Space Managers get reminders.`}
    onCancel={onClose}
    onSubmit={() => { if (graceDays !== null) mutation.mutate({ archive_on: archived || !when ? null : when.toISOString(), purge_grace_days: graceDays, note: note.trim(), confirm_slug: slug.trim() } satisfies ScheduleBody); }}>
    {moved ? <MovedOutNotice moved={moved} checked={runsThere} onChange={setRunsThere} /> : null}
    {!archived ? <Field label={t`Archive on`} hint={t`Your local time. It must be in the future.`}>
      <input className="desk-input" type="datetime-local" value={archiveOn} onChange={event => setArchiveOn(event.target.value)} />
    </Field> : null}
    <Field label={t`Grace period before the purge (days)`} hint={t`Between 1 and 3650 days.`} error={graceProblem ?? undefined}>
      <input className="desk-input" type="number" min={1} max={3650} inputMode="numeric" value={shownBoxText(grace)} onChange={event => setGrace(boxText(event.target))} />
    </Field>
    <Field label={t`Note (optional)`} hint={t`Shown to other platform operators, not to the space.`}>
      <textarea className="desk-input min-h-20" maxLength={500} value={note} onChange={event => setNote(event.target.value)} />
    </Field>
    <Field label={t`Type ${ph({ cardSlug: card.slug })} to confirm`}>
      <ConfirmWordInput value={slug} onChange={event => setSlug(event.target.value)} />
    </Field>
  </ActionDialog>;
}
