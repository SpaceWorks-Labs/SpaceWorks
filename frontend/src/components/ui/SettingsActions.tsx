import { t } from "@lingui/core/macro";
import { BoxArt } from "../BoxSpinner";
import { useUnsavedWork } from "../../lib/unsavedWork";
export type SettingsActionsProps = { onDiscard: () => void; onSave?: () => void; pending?: boolean; disabled?: boolean;
  /** False when the bar is drawn with nothing typed, for example under a failed save. Then it does not guard. */
  dirty?: boolean };
// Mostly rendered only while an editor holds unsaved input, so rendering it registers the editor with the leave guard.
// A bar that is drawn at other times too says so with `dirty`.
// `data-settings-unsaved` lets a settings dialog ask "is anything dirty here?" before it closes.
export function SettingsActions({ onDiscard, onSave, pending, disabled, dirty = true }: SettingsActionsProps) {
  const unsaved = dirty || Boolean(pending);
  useUnsavedWork(unsaved);
  return <div data-settings-unsaved={unsaved ? "" : undefined} className="sw-sticky-footer flex flex-wrap justify-end gap-2 border-t border-line bg-panel px-4 pt-4">
    <button type="button" className="desk-button" disabled={pending} onClick={onDiscard}>{t`Discard`}</button>
    <button type={onSave ? "button" : "submit"} className="desk-button-primary" aria-busy={pending || undefined}
      disabled={disabled || pending} onClick={onSave}>{pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save changes`}</button>
  </div>;
}
