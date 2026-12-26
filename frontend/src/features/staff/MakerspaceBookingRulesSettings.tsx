import { ph, t } from "@lingui/core/macro";
import { SettingsQueryState } from "./SettingsQueryState";
import { ErrorBlock, ErrorText, Pagination } from "../../components/ui";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsRow } from "../../components/ui";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StructuredApiError, staffRequest } from "../../lib/api";
import { useStaffGet } from "./StaffPanels";
import type { Makerspace } from "./panels/shared";
import { bookingKeys } from "./bookingsApi";
import type { Paginated } from "./eventsApiTypes";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText, shownBoxText, typedNumberOrNaN } from "../../lib/typedNumber";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { changedOnly } from "../../lib/keepTyped";
import { useServerDraft } from "../../lib/useServerDraft";

type SpaceRules = {
  id: number;
  name: string;
  is_active: boolean;
  approval_mode: "instant" | "approve";
  min_booking_duration_minutes: number;
  max_booking_duration_minutes: number;
  booking_lead_time_minutes: number;
  max_booking_advance_days: number;
  buffer_before_minutes: number;
  buffer_after_minutes: number;
  cancellation_cutoff_hours: number;
};

type RuleField =
  | "min_booking_duration_minutes"
  | "max_booking_duration_minutes"
  | "booking_lead_time_minutes"
  | "max_booking_advance_days"
  | "buffer_before_minutes"
  | "buffer_after_minutes"
  | "cancellation_cutoff_hours"
  | "approval_mode";
type NumberRuleField = Exclude<RuleField, "approval_mode">;
type RuleDraft = Record<NumberRuleField, string> & {
  approval_mode: SpaceRules["approval_mode"];
};
type FieldErrors = Partial<Record<RuleField, string>>;

// Built per render so the labels follow a locale switch.
// r2 F3: the same limits as the server (bookings/services_rules.py), so a value it would refuse is caught here.
const NUMBER_FIELDS = (): Array<{ key: NumberRuleField; label: string; min: number; max: number }> => [
  { key: "min_booking_duration_minutes", label: t`Minimum booking duration (minutes)`, min: 1, max: 43200 },
  { key: "max_booking_duration_minutes", label: t`Maximum booking duration (minutes)`, min: 1, max: 43200 },
  { key: "booking_lead_time_minutes", label: t`Booking lead time (minutes)`, min: 0, max: 525600 },
  { key: "max_booking_advance_days", label: t`Maximum booking advance (days)`, min: 1, max: 3650 },
  { key: "buffer_before_minutes", label: t`Buffer before (minutes)`, min: 0, max: 1440 },
  { key: "buffer_after_minutes", label: t`Cleanup after (minutes)`, min: 0, max: 1440 },
  { key: "cancellation_cutoff_hours", label: t`Cancellation cutoff (hours before start)`, min: 0, max: 8760 },
];
const NUMBER_KEYS: NumberRuleField[] = ["min_booking_duration_minutes", "max_booking_duration_minutes", "booking_lead_time_minutes",
  "max_booking_advance_days", "buffer_before_minutes", "buffer_after_minutes", "cancellation_cutoff_hours"];
const RULE_FIELDS: RuleField[] = [...NUMBER_KEYS, "approval_mode"];

export function MakerspaceBookingRulesSettings({ makerspace }: { makerspace: Pick<Makerspace, "id"> }) {
  const [page, setPage] = useState(1);
  useEffect(() => { setPage(1); }, [makerspace.id]);
  const pageSize = 24;
  const spaces = useStaffGet<Paginated<SpaceRules>>(
    ["booking-rule-spaces", makerspace.id, page],
    `/admin/makerspaces/${makerspace.id}/spaces/?page=${page}&page_size=${pageSize}`,
  );
  useStepBackPage(spaces, page, setPage);
  const activeSpaces = spaces.data?.results.filter((space) => space.is_active) ?? [];

  return (
    <SettingsQueryState query={spaces} resource={t`booking rules`}><SettingsRow label={t`Booking rules per space`} helper={t`Buffers reserve time around each booking. A cancellation cutoff of 0 allows members to cancel any time before the booking starts.`}><div className="@container grid min-w-0 gap-4">


      {spaces.isLoading ? <LogoLoader label={t`Loading bookable spaces…`} size={48} className="min-h-16 py-3" /> : null}
      {!spaces.isLoading && activeSpaces.length === 0 ? (
        <p className="mt-3 text-sm text-muted">{t`No active bookable spaces on this page.`}</p>
      ) : null}
      {activeSpaces.length > 0 ? (
        <div className="mt-4 grid min-w-0 gap-4">
          {activeSpaces.map((space) => (
            <SpaceRuleRow key={space.id} makerspaceId={makerspace.id} space={space} />
          ))}
        </div>
      ) : null}
      {spaces.error ? <ErrorBlock error={isRetryable(spaces.error) ? (new Error(t`Couldn't load booking rules. Try again.`)) : spaces.error} onRetry={isRetryable(spaces.error) ? () => { void spaces.refetch(); } : undefined} /> : null}
      {spaces.data ? <Pagination page={page} count={spaces.data.count} pageSize={pageSize} totalPages={Math.ceil(spaces.data.count / pageSize)} onChange={setPage} disabled={spaces.isFetching} /> : null}
    </div></SettingsRow></SettingsQueryState>
  );
}

function SpaceRuleRow({ makerspaceId, space }: { makerspaceId: number; space: SpaceRules }) {
  const queryClient = useQueryClient();
  // r3 F4: a refetch (a colleague saving another rule) never replaces typed boxes; untouched ones follow the server.
  const server = useMemo(() => draftFromSpace(space), [space]);
  const { value: draft, loaded, set: setDraft, reset, saved, changedElsewhere } = useServerDraft(server);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [rowError, setRowError] = useState("");

  const updateRules = useMutation({
    mutationFn: (sent: RuleDraft) =>
      staffRequest<SpaceRules>(`/admin/spaces/${space.id}/booking-rules/`, {
        method: "PATCH",
        // Only the changed rules: an old page never puts back what a colleague changed.
        body: JSON.stringify(changedOnly(rulesOf(sent), rulesOf(loaded))),
      }),
    onMutate: () => {
      setFieldErrors({});
      setRowError("");
    },
    onError: (error) => {
      const parsed = parseRuleErrors(error);
      setFieldErrors(parsed.fieldErrors);
      setRowError(parsed.rowError);
    },
    onSuccess: (data, sent) => {
      queryClient.setQueriesData<Paginated<SpaceRules>>({ queryKey: ["booking-rule-spaces", makerspaceId] },
        old => old && { ...old, results: old.results.map(row => row.id === space.id ? { ...row, ...data } : row) });
      saved(sent, draftFromSpace({ ...space, ...data }));
      queryClient.invalidateQueries({ queryKey: ["booking-rule-spaces", makerspaceId] });
      queryClient.invalidateQueries({ queryKey: bookingKeys.spaces(makerspaceId) });
      queryClient.invalidateQueries({ queryKey: bookingKeys.detail(space.id) });
    },
  });
  const dirty = JSON.stringify(draft) !== JSON.stringify(loaded);
  // P7-F2: an emptied box is refused here, never sent as 0 (0 cutoff = "cancel any time").
  const fields = NUMBER_FIELDS();
  const localErrors: FieldErrors = Object.fromEntries(fields.map(({ key, min, max }) => [key, parseIntegerDraft(draft[key], min, max).error ?? undefined]));
  const invalid = fields.some(({ key }) => localErrors[key]);
  const submit = () => { if (dirty && !invalid && !updateRules.isPending) updateRules.mutate(draft); };
  const errorId = (key: RuleField) => `booking-rule-${space.id}-${key}-error`;

  return (
    <form
      className="grid min-w-0 gap-3 rounded-md border border-line p-4"
      data-unwatched=""
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <h4 className="text-sm font-semibold text-ink">{space.name}</h4>
      <div className="grid min-w-0 gap-3 @md:grid-cols-2">
        {fields.map(({ key, label, min, max }) => { const error = localErrors[key] ?? fieldErrors[key]; return (
          <label className="grid min-w-0 content-start gap-1 text-sm text-ink" key={key}>
            <span className="font-semibold">{label}</span>
            <input
              aria-label={t`${ph({ fieldLabel: label })} for ${ph({ spaceName: space.name })}`}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? errorId(key) : undefined}
              className="desk-input"
              type="number"
              min={min}
              max={max}
              value={shownBoxText(draft[key])}
              disabled={updateRules.isPending}
              onChange={(event) => { const text = boxText(event.target); setDraft((current) => ({ ...current, [key]: text })); }}
            />
            {/* P7-F5: the error is tied to its input, so a screen reader hears which field failed. */}
            {error ? <span id={errorId(key)} className="text-xs text-danger">{error}</span> : null}
          </label>
        ); })}
        <label className="grid min-w-0 content-start gap-1 text-sm text-ink">
          <span className="font-semibold">{t`Approval mode`}</span>
          <select
            aria-label={t`Approval mode for ${ph({ spaceName: space.name })}`}
            aria-invalid={fieldErrors.approval_mode ? true : undefined}
            aria-describedby={fieldErrors.approval_mode ? errorId("approval_mode") : undefined}
            className="desk-input"
            value={draft.approval_mode}
            disabled={updateRules.isPending}
            onChange={(event) => setDraft((current) => ({
              ...current,
              approval_mode: event.target.value as SpaceRules["approval_mode"],
            }))}
          >
            <option value="instant">{t`Instant confirmation`}</option>
            <option value="approve">{t`Staff approval required`}</option>
          </select>
          {fieldErrors.approval_mode ? (
            <span id={errorId("approval_mode")} className="text-xs text-danger">{fieldErrors.approval_mode}</span>
          ) : null}
        </label>
      </div>
      <ChangedElsewhereNote show={changedElsewhere && !updateRules.isPending} />
      <div>
        <SettingsEditorActions dirty={dirty} onDiscard={() => { reset(); setFieldErrors({}); setRowError(""); }} pending={updateRules.isPending} disabled={updateRules.isPending || invalid} />
      </div>
      {rowError ? <ErrorText message={rowError} onRetry={isRetryable(updateRules.error) && dirty ? submit : undefined} /> : null}
    </form>
  );
}

function rulesOf(draft: RuleDraft) {
  return { ...Object.fromEntries(NUMBER_KEYS.map((key) => [key, typedNumberOrNaN(draft[key])])), approval_mode: draft.approval_mode };
}

function draftFromSpace(space: SpaceRules): RuleDraft {
  return {
    min_booking_duration_minutes: String(space.min_booking_duration_minutes),
    max_booking_duration_minutes: String(space.max_booking_duration_minutes),
    booking_lead_time_minutes: String(space.booking_lead_time_minutes),
    max_booking_advance_days: String(space.max_booking_advance_days),
    buffer_before_minutes: String(space.buffer_before_minutes),
    buffer_after_minutes: String(space.buffer_after_minutes),
    cancellation_cutoff_hours: String(space.cancellation_cutoff_hours),
    approval_mode: space.approval_mode,
  };
}

function parseRuleErrors(error: unknown): { fieldErrors: FieldErrors; rowError: string } {
  if (!(error instanceof StructuredApiError) || error.status !== 400) {
    return {
      fieldErrors: {},
      rowError: error instanceof Error ? error.message : t`Unable to save booking rules.`,
    };
  }

  const fieldErrors: FieldErrors = {};
  RULE_FIELDS.forEach((field) => {
    const message = errorMessage(error.body[field]);
    if (message) fieldErrors[field] = message;
  });
  const rowError = [errorMessage(error.body.detail), errorMessage(error.body.non_field_errors)]
    .filter(Boolean)
    .join(" ");

  return {
    fieldErrors,
    rowError: rowError || (Object.keys(fieldErrors).length === 0 ? error.message : ""),
  };
}

function errorMessage(value: unknown) {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.filter((item) => typeof item === "string").join(" ");
  return "";
}
