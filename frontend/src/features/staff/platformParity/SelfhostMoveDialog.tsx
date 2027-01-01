import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { Field, Modal } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "../platformSpaces/ActionDialog";
import { PiiAccessBanner } from "../PiiAccessBanner";
import { useMoveWindowClosed } from "../useMoveWindowClosed";
import { MoveWindowCheckError } from "../MoveWindowCheckError";
import { useMoveAction, type MoveAction, type SelfhostMove } from "./selfhostMovesApi";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Copy = { title: string; confirm: string; done: string; danger?: boolean; message: (space: string) => string };
const getCopy = (): Record<MoveAction, Copy> => ({
  approve: { title: t`Approve this move`, confirm: t`Approve move`, done: t`Move approved.`,
    message: space => t`You can then export ${space} for its new server. Nothing leaves the platform until you export it.` },
  reject: { title: t`Decline this move`, confirm: t`Decline move`, done: t`Move declined.`, danger: true,
    message: space => t`The request from ${space} is closed and the space stays on this platform.` },
  export: { title: t`Export this space`, confirm: t`Start export`, done: t`Export started.`,
    message: space => t`The data of ${space} is packed and encrypted to the key below. Only the server holding the matching private key can open it. Nobody can change ${space} while the export runs: about 15 minutes, plus the time to copy the data.` },
  discard: { title: t`Delete the export file`, confirm: t`Delete file`, done: t`Export file deleted.`, danger: true,
    message: space => t`The encrypted export of ${space} is deleted from storage and can no longer be downloaded.` },
});
const NOTE_MAX = 500;
const AGE_KEY = /^age1\S{20,}$/i;

/** Approve, decline, export or delete the file of one move; each goes through a confirm dialog. */
export function SelfhostMoveDialog({ move, action, onClose }: { move: SelfhostMove; action: MoveAction; onClose: () => void }) {
  const copy = getCopy()[action];
  const mutation = useMoveAction(move.id, action);
  const moveWindow = useMoveWindowClosed(move.makerspace, action === "export");
  const [note, setNote] = useState("");
  const [recipient, setRecipient] = useState("");
  useUnsavedWork([note, recipient].some(Boolean));
  const key = recipient.trim();
  const keyError = key && !AGE_KEY.test(key) ? t`This is not a valid encryption key. It starts with age1.` : undefined;
  const body: Record<string, string> = action === "export" ? { recipient: key } : action === "discard" ? {} : { note: note.trim() };
  // Opening the window here switches this dialog to the export form.
  if (moveWindow.unknown) return <Modal open title={copy.title} onClose={onClose}
    footer={<button type="button" className="desk-button w-full sm:w-auto" onClick={onClose}>{t`Cancel`}</button>}>
    {moveWindow.error ? <MoveWindowCheckError check={moveWindow} /> : <p className="text-sm text-muted">{t`Loading…`}</p>}
  </Modal>;
  if (moveWindow.closed) return <Modal open title={copy.title} onClose={onClose}
    footer={<button type="button" className="desk-button w-full sm:w-auto" onClick={onClose}>{t`Cancel`}</button>}>
    <div className="grid gap-4">
      <p className="text-sm text-muted">{t`The export holds everyone's personal data. Open personal data access for ${ph({ space: move.makerspace_name })} first, then start the export.`}</p>
      <PiiAccessBanner makerspaceId={move.makerspace} compact />
    </div>
  </Modal>;
  return <ActionDialog title={copy.title} confirmLabel={copy.confirm} tone={copy.danger ? "danger" : "default"}
    message={copy.message(move.makerspace_name)} pending={mutation.isPending} error={mutation.error} onCancel={onClose}
    canSubmit={action !== "export" || Boolean(key && !keyError)}
    onSubmit={() => mutation.mutate(body, { onSuccess: () => { toast(copy.done); onClose(); } })}>
    {action === "approve" || action === "reject" ? <Field label={t`Note (optional)`} hint={t`${ph({ noteCount: note.length })}/${NOTE_MAX} characters.`}>
      <textarea className="desk-input min-h-20" value={note} maxLength={NOTE_MAX} onChange={event => setNote(event.target.value)} />
    </Field> : null}
    {action === "export" ? <Field label={t`The new server's encryption key (starts with age1)`} error={keyError}
      hint={t`Paste the encryption key (public key) of the server the space is moving to. Never paste this platform's own key.`}>
      <input className="desk-input code-text" value={recipient} maxLength={200} spellCheck={false} autoComplete="off"
        placeholder={t`age1…`} onChange={event => setRecipient(event.target.value)} />
    </Field> : null}
  </ActionDialog>;
}
