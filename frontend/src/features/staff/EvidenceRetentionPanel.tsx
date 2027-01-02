import { formatLocale, formatNumber } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ConfirmDialog, SettingsRow } from "../../components/ui";
import { useEffect, useState, type FormEvent } from "react";

import { AbandonedUploadCleanupSection } from "./AbandonedUploadCleanupSection";

import { StructuredApiError } from "../../lib/api";
import {
  useEvidenceRetentionPolicy,
  useEvidenceRetentionPreview,
  useUpdateEvidenceRetention,
} from "./evidenceRetentionApi";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText, shownBoxText } from "../../lib/typedNumber";


// P6-F10: Intl's "megabyte" is decimal (10^6 bytes), so divide by 1,000,000, not 2^20.
const bytes = (value: number) => new Intl.NumberFormat(formatLocale(), {
  style: "unit",
  unit: "megabyte",
  maximumFractionDigits: 1,
}).format(value / 1_000_000);

const errorText = (error: unknown) =>
  error instanceof StructuredApiError
    ? error.detail ?? error.message
    : t`Unable to load evidence retention settings.`;

export function EvidenceRetentionPanel({ makerspaceId }: { makerspaceId: number }) {
  const policy = useEvidenceRetentionPolicy(makerspaceId);
  const update = useUpdateEvidenceRetention(makerspaceId);
  const effectiveDays = policy.data?.effective_days ?? 0;
  const [days, setDays] = useState("");
  const [daysTouched, setDaysTouched] = useState(false);
  const [confirmation, setConfirmation] = useState<{ override: number | null; days: number } | null>(null);
  const { value: numericDays, error: daysError } = parseIntegerDraft(days, 30, 3650);
  const validDays = numericDays !== null;
  const previewDays = confirmation?.days ?? (validDays ? numericDays : effectiveDays);
  const preview = useEvidenceRetentionPreview(
    makerspaceId, effectiveDays, Boolean(policy.data),
    previewDays !== effectiveDays ? previewDays : undefined,
  );
  const matchingPreview = preview.data?.policy_days === previewDays ? preview.data : undefined;

  useEffect(() => {
    if (policy.data) { setDays(String(policy.data.effective_days)); setDaysTouched(false); }
  // eslint-disable-next-line react-hooks/exhaustive-deps -- the draft is reseeded only when the stored policy values change; depending on policy.data would overwrite a typed value on every refetch
  }, [policy.data?.effective_days, policy.data?.override_days]);

  const save = (override: number | null) => {
    if (!policy.data || update.isPending || confirmation) return;
    const proposedDays = override ?? policy.data.platform_default_days;
    if (proposedDays < effectiveDays) {
      update.reset();
      setConfirmation({ override, days: proposedDays });
    } else {
      update.mutate({ object_retention_days: override });
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (validDays) save(numericDays);
  };

  if (policy.isLoading) return <SettingsQueryState query={policy} resource={t`evidence retention`} />;
  if (policy.error) return <SettingsQueryState query={policy} resource={t`evidence retention`} />;
  if (!policy.data) return null;

  return (
    <><SettingsRow label={t`Evidence photo retention`} helper={t`Attached evidence rows are immutable and are never deleted; audit history is append-only. Stored image bytes expire after the effective window.`}><div className="@container grid min-w-0 gap-4">


      <p className="mt-2 text-sm font-semibold text-warn-ink" role="note">
        {t`Expiry is irreversible in live storage; older backups may still contain historical photos.`}</p>
      <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={submit}>
        <label className="grid gap-1 text-sm font-semibold text-ink">
          {t`Retention days`}<input
            className="desk-input w-40"
            type="number"
            min="30"
            max="3650"
            value={shownBoxText(days)}
            aria-invalid={daysError !== null || undefined}
            disabled={Boolean(confirmation) || update.isPending}
            onChange={(event) => { setDays(boxText(event.target)); setDaysTouched(true); }}
            required
          />{daysError ? <span className="font-normal text-danger">{daysError}</span> : null}
        </label>
        <SettingsEditorActions dirty={days !== String(effectiveDays) || (daysTouched && policy.data.override_days === null)} onDiscard={() => { setDays(String(effectiveDays)); setDaysTouched(false); }} pending={update.isPending} disabled={!validDays || update.isPending || Boolean(confirmation)} />
        <button
          className="desk-button"
          type="button"
          disabled={update.isPending || Boolean(confirmation) || policy.data.override_days === null}
          onClick={() => save(null)}
        >
          {t`Use platform default`}</button>
      </form>
      <p className="mt-2 text-xs text-muted">
        {policy.data.override_days === null
          ? t`Inherited platform default: ${ph({ platformDefaultDays: policy.data.platform_default_days })} days.`
          : t`This space keeps photos for ${ph({ overrideDays: policy.data.override_days })} days (the platform standard is ${ph({ platformDefaultDays: policy.data.platform_default_days })}).`}
        {policy.data.object_expiry_enabled ? t` Automatic expiry is enabled.` : t` Automatic expiry is disabled.`}
      </p>
      {update.error ? <p className="mt-2 text-sm text-danger" role="alert">{errorText(update.error)}</p> : null}
      <SettingsQueryState query={preview} resource={t`retention preview`}><div className="mt-3 rounded-lg border border-line bg-surface p-3 text-sm">
        {preview.isLoading ? <span className="text-muted">{t`Calculating preview…`}</span> : null}
        {preview.error ? <span className="text-danger">{errorText(preview.error)}</span> : null}
        {matchingPreview ? (
          <p>
            <span className="font-semibold">{t`Preview:`}</span>{t` ${ph({ objectCandidates: formatNumber(matchingPreview.object_candidates) })} photo objects (${ph({ bytes: bytes(matchingPreview.candidate_bytes) })}) are eligible as of ${ph({ asOf: new Date(matchingPreview.as_of).toLocaleString(formatLocale()) })}.`}
            {matchingPreview.has_more ? t` The first sweep will continue in bounded batches.` : ""}
          </p>
        ) : null}
      </div></SettingsQueryState>

      {confirmation && (!matchingPreview || preview.isError) ? (
        <LiveStatus as="div" className="text-sm text-muted">
          {preview.isFetching ? t`Calculating the impact of the shorter window…` : t`The impact of the shorter window could not be verified.`}
          <button type="button" className="desk-button-ghost" onClick={() => setConfirmation(null)}>{t`Cancel`}</button>
        </LiveStatus>
      ) : null}
      {confirmation && matchingPreview && !preview.isError ? (
        <ConfirmDialog open tone="danger" safePrimary title={t`Shorten photo retention?`}
          message={t`With a ${ph({ confirmationDays: confirmation.days })}-day window, ${ph({ objectCandidates: formatNumber(matchingPreview.object_candidates) })} photo objects (${ph({ bytes: bytes(matchingPreview.candidate_bytes) })}) are eligible for permanent deletion when automatic expiry runs.`}
          confirmLabel={t`Shorten retention`} pending={update.isPending} error={update.error}
          onCancel={() => setConfirmation(null)}
          onConfirm={() => update.mutate({ object_retention_days: confirmation.override }, {
            onSuccess: () => setConfirmation(null),
          })} />
      ) : null}
    </div></SettingsRow><AbandonedUploadCleanupSection
        policy={policy.data}
        preview={preview.data}
        pending={update.isPending}
        onChange={(changes) => update.mutate(changes)}
      /></>
  );
}
