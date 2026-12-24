import { t } from "@lingui/core/macro";
import { useId, type ReactNode } from "react";
import { Modal } from "./Modal";
import { useStatusAnnouncement } from "./EmptyState";
import { ErrorBlock } from "./ErrorBlock";

export type ConfirmDialogProps = {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "danger" | "default";
  onConfirm: () => void;
  onCancel: () => void;
  pending?: boolean;
  confirmDisabled?: boolean;
  safePrimary?: boolean;
  /** A failed confirm shows its refusal inside the dialog, not behind the modal (UX-B 1.0.0). */
  error?: unknown;
  /** What exactly the confirm acts on (names, amounts), between the consequence and the buttons. */
  children?: ReactNode;
};

/** A slow confirm says it is running; the disabled buttons alone look stuck. */
function PendingNote() {
  const message = t`Working…`;
  return <p role={useStatusAnnouncement(message)} className="mt-3 text-sm text-muted">{message}</p>;
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = t`Confirm`,
  cancelLabel = t`Cancel`,
  tone = "default",
  onConfirm,
  onCancel,
  pending = false,
  confirmDisabled = false,
  safePrimary = false,
  error,
  children,
}: ConfirmDialogProps) {
  const messageId = useId();
  // The consequence is read with the title, and an in-flight confirm cannot be dismissed by
  // Escape or the backdrop. (role stays "dialog": every screen and test finds confirms by it.)
  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={title}
      busy={pending}
      describedBy={messageId}
      footer={(
        <div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
          <button className={`${safePrimary ? "desk-button-primary" : "desk-button"} w-full sm:w-auto`} type="button" disabled={pending} onClick={onCancel}>
            {cancelLabel}
          </button>
          <button
            className={`${safePrimary ? "desk-button-danger-outline" : tone === "danger" ? "desk-button-danger" : "desk-button-primary"} w-full sm:w-auto`}
            type="button"
            disabled={pending || confirmDisabled}
            aria-busy={pending || undefined}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      )}
    >
      <p id={messageId} className={tone === "danger" ? "break-words rounded-control border border-danger-line bg-panel p-4 text-sm text-danger" : "break-words text-sm text-muted"}>{message}</p>
      {children}
      {pending ? <PendingNote /> : null}
      {error ? <ErrorBlock className="mt-3" error={error} /> : null}
    </Modal>
  );
}
