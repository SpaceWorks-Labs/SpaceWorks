import { ph, t } from "@lingui/core/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsRow } from "../../components/ui";
import { useEffect, type FormEvent } from "react";
import { useServerDraft } from "../../lib/useServerDraft";

import type {
  EvidenceRetentionPatch,
  EvidenceRetentionPolicy,
  EvidenceRetentionPreview,
} from "./evidenceRetentionApi";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText, shownBoxText } from "../../lib/typedNumber";

type Props = {
  policy: EvidenceRetentionPolicy;
  preview: EvidenceRetentionPreview | undefined;
  pending: boolean;
  onChange: (changes: EvidenceRetentionPatch) => void;
};

// Abandoned-upload cleanup is a separate, default-off control from object expiry: it
// deletes only old presign rows that no workflow ever consumed.
export function AbandonedUploadCleanupSection({ policy, preview, pending, onChange }: Props) {
  const { value: days, set: setDays, saved, reset, edited: daysTouched } = useServerDraft(String(policy.abandoned_upload_effective_days));
  // The saved age arrives: the age that was sent is done with, one typed after it stays.
  useEffect(() => { saved(String(policy.abandoned_upload_effective_days)); },
    [policy.abandoned_upload_effective_days, policy.abandoned_upload_override_days, saved]);

  const age = parseIntegerDraft(days, 1, 3650);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (age.value !== null) onChange({ abandoned_upload_retention_days: age.value });
  };

  return (
    <SettingsRow label={t`Abandoned upload cleanup`} helper={t`Removes only old upload slots that were never used by any handover. Attached evidence rows are immutable and are never deleted, and photos recorded before this feature (legacy) are never eligible.`}><div className="@container grid min-w-0 gap-4">


      <label className="min-h-11 mt-3 flex items-center gap-2 text-sm font-semibold text-ink">
        <input
          type="checkbox"
          checked={policy.abandoned_upload_cleanup_enabled}
          disabled={pending}
          onChange={(event) => onChange({ abandoned_upload_cleanup_enabled: event.target.checked })}
        />
        {t`Clean up never-used uploads for this space`}</label>
      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={submit}>
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Abandoned upload age (days)`}<input
            className="desk-input w-40"
            type="number"
            min="1"
            max="3650"
            value={shownBoxText(days)}
            aria-invalid={age.error !== null || undefined}
            onChange={(event) => { setDays(boxText(event.target)); }}
            required
          />{age.error ? <span className="font-normal text-danger">{age.error}</span> : null}
        </label>
        <SettingsEditorActions dirty={days !== String(policy.abandoned_upload_effective_days) || (daysTouched && policy.abandoned_upload_override_days === null)} onDiscard={reset} pending={pending} disabled={pending || age.value === null} />
        <button
          className="desk-button"
          type="button"
          disabled={pending || policy.abandoned_upload_override_days === null}
          onClick={() => onChange({ abandoned_upload_retention_days: null })}
        >
          {t`Use platform age`}</button>
      </form>
      <p className="mt-2 text-xs text-muted">
        {t`Platform age ${ph({ abandonedUploadPlatformDefaultDays: policy.abandoned_upload_platform_default_days })} days. `}
        {policy.abandoned_upload_global_enabled
          ? t`Cleanup is enabled for this deployment.`
          : t`Cleanup is switched off for this deployment; nothing is deleted until the operator enables it.`}
      </p>
      {preview ? (
        <p className="mt-2 text-sm">
          <span className="font-semibold">{t`Abandoned uploads:`}</span>
          {t` ${ph({ abandonedUploadCandidates: preview.abandoned_upload_candidates })} never-used uploads are eligible.`}
          {preview.abandoned_upload_has_more ? t` Cleanup continues in bounded batches.` : ""}
          {t` Late-write receipts: ${ph({ lateWriteReceipts: preview.late_write_receipts })} (${ph({ lateWriteReceiptsDue: preview.late_write_receipts_due })} due).`}
        </p>
      ) : null}
    </div></SettingsRow>
  );
}
