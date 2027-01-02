import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { PositionedLayoutEditor } from "../../components/print-layout/PositionedLayoutEditor";
import { layoutFits, syncElements } from "../../components/print-layout/positionedLayout";
import type { StaffEvent } from "./eventsApi";
import { badgeQuestions, hasQuestions } from "../forms/customFormTypes";
import {
  type BadgeTemplate,
  useEventBadgeTemplate,
  useGenerateEventBadges,
  useSaveEventBadgeTemplate,
} from "./eventsBadgeApi";
import { eventErrorText } from "./eventUi";
import { DeskBadgeSwitch } from "./eventBadges/DeskBadgeSwitch";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { CommitNumberBox } from "../../components/ui/CommitNumber";
import { useServerDraft } from "../../lib/useServerDraft";

function safeFilename(title: string) {
  return `${title.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-|-$/g, "") || "event"}-badges.pdf`;
}

export function EventBadgeActions({ event, makerspaceId, selectedIds, includeAttended, onIncludeAttended, canEdit = true, canPrint = true }: {
  event: StaffEvent;
  makerspaceId: number;
  selectedIds: number[];
  includeAttended: boolean;
  onIncludeAttended: (value: boolean) => void;
  canEdit?: boolean; canPrint?: boolean;
}) {
  const templateQuery = useEventBadgeTemplate(event.id, canEdit);
  const save = useSaveEventBadgeTemplate(makerspaceId, event.id);
  const generate = useGenerateEventBadges(event.id);
  const { value: draft, set: setDraft, saved } = useServerDraft<BadgeTemplate | null>(templateQuery.data ?? null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);
  const options = [
    ["name", t`Name`], ["event_title", t`Event`], ["date_time", t`Date and time`],
    ["location", t`Location`], ["registration_number", t`Registration number`],
    ["crew_role", t`Crew role (blank for participants)`],
    ...badgeQuestions(event.custom_form).filter((question) => event.badge_sensitive_fields_allowed || draft?.fields.includes(`custom:${question.id}`)).map((question) => [`custom:${question.id}`, question.label] as const),
  ] as const;
  const error = templateQuery.error || save.error || generate.error;

  function toggleField(selector: string) {
    if (!draft) return;
    const fields = draft.fields.includes(selector)
      ? draft.fields.filter((item) => item !== selector)
      : [...draft.fields, selector];
    if (fields.length) setDraft({ ...draft, fields,
      elements: syncElements(fields, draft.elements, draft.card_width_mm, draft.card_height_mm) });
  }

  function savePdf(blob: Blob) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = safeFilename(event.title);
    link.click();
    URL.revokeObjectURL(url);
  }

  const payload = { registration_ids: selectedIds, include_attended: includeAttended };
  const eventAllowsPrinting = ["published", "completed"].includes(event.status);
  const generationDisabled = !selectedIds.length || generate.isPending || !eventAllowsPrinting;

  return <div className="my-4 rounded-md border border-line p-4">
    <DeskBadgeSwitch key={event.id} makerspaceId={makerspaceId} eventId={event.id} eventVersion={(event as StaffEvent & { version?: number }).version}
      registrationIds={selectedIds} canEdit={canEdit} canPrint={canPrint && eventAllowsPrinting} />
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h4 className="font-semibold text-ink">{t`Attendee badges`}</h4><p className="text-xs text-muted">{t`Print display fields only. Badges contain no contact details or check-in credentials.`}</p></div>
      {canPrint ? <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={generationDisabled} onClick={() => generate.mutate(payload, { onSuccess: (blob) => setPreviewUrl(URL.createObjectURL(blob)) })}>{t`Preview`}</button>
      <button className="desk-button-primary" type="button" disabled={generationDisabled} onClick={() => generate.mutate(payload, { onSuccess: savePdf })}>{generate.isPending ? <><BoxArt size={16} mono />{t`Generating…`}</> : t`Download PDF (${ph({ selectedIdsCount: selectedIds.length })})`}</button></div> : null}
    </div>
    {canPrint ? <label className="mt-3 flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={includeAttended} onChange={(e) => onIncludeAttended(e.target.checked)} />{t`Allow attended registrations`}</label> : null}
    {canEdit && templateQuery.isLoading ? <LogoLoader label={t`Loading badge template…`} size={48} className="min-h-16 py-3" /> : null}
    {canEdit && templateQuery.isError && isRetryable(templateQuery.error) ? <button className="desk-button mt-2" type="button" onClick={() => { void templateQuery.refetch(); }}>{t`Retry badge template`}</button> : null}
    {canEdit && draft ? <details className="mt-3"><summary className="cursor-pointer font-semibold text-ink">{t`Badge template`}</summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="text-sm">{t`Paper`}<select className="desk-input mt-1 w-full" value={draft.paper_size} onChange={(e) => setDraft({ ...draft, paper_size: e.target.value as BadgeTemplate["paper_size"] })}><option value="A4">A4</option><option value="LETTER">{t`Letter`}</option></select></label>
        <label className="text-sm">{t`Orientation`}<select className="desk-input mt-1 w-full" value={draft.orientation} onChange={(e) => setDraft({ ...draft, orientation: e.target.value as BadgeTemplate["orientation"] })}><option value="portrait">{t`Portrait`}</option><option value="landscape">{t`Landscape`}</option></select></label>
        <label className="text-sm">{t`Card width (mm)`}<CommitNumberBox live className="desk-input mt-1 w-full" min={40} max={150} value={draft.card_width_mm} onCommit={next => setDraft({ ...draft, card_width_mm: next })} /></label>
        <label className="text-sm">{t`Card height (mm)`}<CommitNumberBox live className="desk-input mt-1 w-full" min={30} max={120} value={draft.card_height_mm} onCommit={next => setDraft({ ...draft, card_height_mm: next })} /></label>
      </div>
      <fieldset className="mt-3"><legend className="font-semibold text-ink">{t`Printed fields`}</legend><div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">{options.map(([value, label]) => <label key={value} className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={draft.fields.includes(value)} onChange={() => toggleField(value)} />{label}</label>)}</div></fieldset>
      {hasQuestions(event.custom_form) && !event.badge_sensitive_fields_allowed ? <p className="mt-2 text-xs text-muted">{t`Custom answers need permission to manage this event's registrations.`}</p>
        : hasQuestions(event.custom_form) && !badgeQuestions(event.custom_form).length ? <p className="mt-2 text-xs text-muted">{t`To print an answer, mark its question "Can print on attendee badges" in the registration form.`}</p> : null}
      <PositionedLayoutEditor widthMm={draft.card_width_mm} heightMm={draft.card_height_mm} gridMm={draft.grid_mm}
        elements={draft.elements} labels={Object.fromEntries(options)} disabled={save.isPending}
        onGridChange={(grid_mm) => setDraft({ ...draft, grid_mm })} onChange={(elements) => setDraft({ ...draft, elements })} />
      <button className="desk-button mt-3" type="button" disabled={save.isPending || !layoutFits(draft.elements, draft.card_width_mm, draft.card_height_mm)} onClick={() => save.mutate({ ...draft, include_qr: false }, { onSuccess: () => saved(draft) })}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save template`}</button>
      {save.isSuccess ? <LiveStatus className="mt-2 text-xs text-success-ink">{t`Badge template saved.`}</LiveStatus> : null}
    </details> : null}
    {previewUrl && canPrint && eventAllowsPrinting ? <div className="mt-3"><iframe className="h-96 w-full border border-line" src={previewUrl} title={t`Attendee badge PDF preview`} /><button className="desk-button mt-2" type="button" onClick={() => setPreviewUrl(null)}>{t`Close preview`}</button></div> : null}
    {error ? <p className="mt-2 text-xs text-danger" role="alert">{eventErrorText(error)}</p> : null}
  </div>;
}
