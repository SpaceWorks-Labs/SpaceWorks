import { t } from "@lingui/core/macro";
import { Callout } from "../../components/ui";
import { useCopyText } from "../../lib/useCopyText";

/** A show-once client secret, with copy and dismiss. Used after create and after rotate. */
export function ApiClientSecretReveal({ secret, onDismiss }: { secret: string; onDismiss: () => void }) {
  // P4-F7: a refused clipboard says so, so nobody presses Done believing the secret was copied.
  const clip = useCopyText(t`Couldn't copy. Select the secret above and copy it before you press Done.`);
  return (
    <div className="mt-3 rounded-md border border-line bg-warn-soft p-3">
      <Callout size="inline" tone="warn" lead={t`Copy the secret now.`} body={t`It’s shown once.`} />
      <p className="mt-2 break-all rounded-md border border-line bg-bg p-2 code-text text-xs text-ink select-all">{secret}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="desk-button" type="button" onClick={() => void clip.copy(secret)}>{clip.status === "copied" ? t`Copied` : t`Copy`}</button>
        <button className="desk-button-primary" type="button" onClick={onDismiss}>{t`Done`}</button>
      </div>
      {clip.message ? <p role={clip.role} className={`mt-2 text-sm ${clip.status === "failed" ? "text-danger" : "text-success-ink"}`}>{clip.message}</p> : null}
    </div>
  );
}
