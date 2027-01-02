import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { ErrorText, Field, SettingsSection } from "../../components/ui";
import { PositionedLayoutEditor } from "../../components/print-layout/PositionedLayoutEditor";
import { layoutFits, syncElements, type PositionedElement } from "../../components/print-layout/positionedLayout";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { downloadPass, useBookingPassDesigner, type BookingPassTemplate } from "./bookingPassApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

const passFields = () => ({ name: t`Display name`, resource: t`Resource`, booking_window: t`Booking window`, reference: t`Booking reference` });
const description = () => t`Passes show only display name, resource, booking window and an optional booking reference. Sample preview uses fictional data. Staff print a pass after recording arrival.`;
type SizeKey = "page_width_mm" | "page_height_mm" | "card_width_mm" | "card_height_mm" | "margin_mm" | "gap_mm";
// [min, max, value shown when the template has none]
const RANGES: Record<SizeKey, [number, number, number | null]> = {
  page_width_mm: [100, 500, null], page_height_mm: [100, 500, null], card_width_mm: [40, 150, 40],
  card_height_mm: [30, 120, 30], margin_mm: [0, 40, 0], gap_mm: [0, 30, 0],
};
const sizeLabels = (): Record<SizeKey, string> => ({
  page_width_mm: t`Page width (mm)`, page_height_mm: t`Page height (mm)`, card_width_mm: t`Card width (mm)`,
  card_height_mm: t`Card height (mm)`, margin_mm: t`Page margin (mm)`, gap_mm: t`Card gap (mm)`,
});

export function BookingPassDesigner({ makerspaceId, spaceId }: { makerspaceId: number; spaceId: number }) {
  const { query, save, preview } = useBookingPassDesigner(makerspaceId, spaceId);
  const [draft, setDraft] = useState<BookingPassTemplate | null>(null);
  // P4-F1: the typed text of each size box; the template only takes a value once it is valid.
  const [raw, setRaw] = useState<Partial<Record<SizeKey, string>>>({});
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (query.data) { setDraft(query.data); setRaw({}); } }, [query.data]);
  const error = query.error ?? save.error ?? preview.error;
  const busy = save.isPending || preview.isPending;
  function change(value: BookingPassTemplate) { setDraft(value); setSaved(false); }
  if (query.isPending) return <LogoLoader label={t`Loading pass layout...`} size={48} className="min-h-24 py-3" />;
  if (query.error || !draft) return <ErrorText message={query.error?.message ?? t`Unable to load pass layout.`} />;
  const width = draft.card_width_mm ?? 90;
  const height = draft.card_height_mm ?? 60;
  const elements = draft.elements as PositionedElement[];
  const sizeKeys: SizeKey[] = [...(draft.paper_size === "custom" ? ["page_width_mm", "page_height_mm"] as const : []),
    "card_width_mm", "card_height_mm", "margin_mm", "gap_mm"];
  const text = (key: SizeKey) => raw[key] ?? String(draft[key] ?? RANGES[key][2] ?? "");
  const fieldError = (key: SizeKey) => parseIntegerDraft(text(key), RANGES[key][0], RANGES[key][1]).error;
  const sizesValid = sizeKeys.every((key) => !fieldError(key));
  const valid = sizesValid && layoutFits(elements, width, height) && elements.length > 0;
  function changeSize(key: SizeKey, value: string) {
    setRaw((current) => ({ ...current, [key]: value }));
    const parsed = parseIntegerDraft(value, RANGES[key][0], RANGES[key][1]);
    if (parsed.value !== null) change({ ...draft!, [key]: parsed.value });
    else setSaved(false);
  }
  return <section aria-label={t`Booking pass designer`} className="grid gap-4">
    <SettingsSection title={t`Printable passes`} description={description()}>
      <div className="grid gap-4 py-5">
        {error ? <ErrorText message={error.message} /> : null}
        {saved ? <LiveStatus className="text-sm text-success-ink">{t`Pass layout saved.`}</LiveStatus> : null}
        <fieldset disabled={busy} className="grid min-w-0 gap-4">
          <legend className="title-section mb-2">{t`Page and card`}</legend>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t`Paper`}><select className="desk-input w-full" value={draft.paper_size} onChange={(e) => change({ ...draft, paper_size: e.target.value as BookingPassTemplate["paper_size"] })}>
              <option value="A4">A4</option><option value="LETTER">{t`Letter`}</option><option value="custom">{t`Custom`}</option>
            </select></Field>
            <Field label={t`Orientation`}><select className="desk-input w-full" value={draft.orientation} onChange={(e) => change({ ...draft, orientation: e.target.value as BookingPassTemplate["orientation"] })}>
              <option value="portrait">{t`Portrait`}</option><option value="landscape">{t`Landscape`}</option>
            </select></Field>
            {sizeKeys.map((key) => <Field key={key} label={sizeLabels()[key]} error={fieldError(key) ?? ""}>
              <input className="desk-input w-full" type="number" inputMode="numeric" min={RANGES[key][0]} max={RANGES[key][1]} step="1"
                value={text(key)} onChange={(e) => changeSize(key, e.target.value)} /></Field>)}
          </div>
          <fieldset className="grid gap-1"><legend className="mb-1 text-sm font-semibold text-ink">{t`Fields on the pass`}</legend>
            <div className="flex flex-wrap gap-x-6">{Object.entries(passFields()).map(([field, label]) => <label key={field} className="flex min-h-11 items-center gap-2 text-sm text-ink">
              <input type="checkbox" checked={elements.some((item) => item.field === field)} onChange={() => {
                const fields = elements.map((item) => item.field);
                const next = fields.includes(field) ? fields.filter((item) => item !== field) : [...fields, field];
                if (next.length) change({ ...draft, elements: syncElements(next, elements, width, height) as BookingPassTemplate["elements"] });
              }} />{label}
            </label>)}</div>
          </fieldset>
        </fieldset>
      </div>
      <div className="min-w-0 py-5">
        <PositionedLayoutEditor widthMm={width} heightMm={height} gridMm={draft.grid_mm ?? 1} elements={elements}
          labels={passFields()} disabled={busy} onGridChange={(grid_mm) => change({ ...draft, grid_mm })}
          onChange={(next) => change({ ...draft, elements: next as BookingPassTemplate["elements"] })} />
      </div>
      <div className="flex flex-wrap justify-end gap-2 pt-5">
        <button type="button" className="desk-button" disabled={busy || !valid} onClick={() => preview.mutate(draft, { onSuccess: downloadPass })}>{preview.isPending ? <><BoxArt size={16} mono />{t`Rendering...`}</> : t`Download sample PDF`}</button>
        <button type="button" className="desk-button-primary" disabled={busy || !valid} onClick={() => save.mutate(draft, { onSuccess: () => setSaved(true) })}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving...`}</> : t`Save pass layout`}</button>
      </div>
    </SettingsSection>
  </section>;
}
