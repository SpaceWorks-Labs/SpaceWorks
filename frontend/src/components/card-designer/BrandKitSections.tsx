// The colour and font parts of the Brand panel (CARD-STUDIO-CANVA B2, B3): colours drawn from the logo with AA hints, the
// colours the space saved, and the heading and body fonts. Each change is one save with `expected_revision`.
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { MAX_SAVED_COLOURS, type SpaceBrandKit, type BrandKitChange } from "./brandApi";
import { ColourInput } from "./inspectorFields";
import { STUDIO_FONTS } from "./studioFonts";
import { rgbCss } from "./studioMath";

type Save = (change: BrandKitChange) => void;

const chip = (ok: boolean) => `rounded-control px-2 py-0.5 text-xs ${ok ? "bg-success-soft text-success-ink" : "bg-warn-soft text-warn-ink"}`;

export function LogoColours({ kit, disabled, onSave }: { kit: SpaceBrandKit; disabled: boolean; onSave: Save }) {
  const colours = kit.logo_colours ?? [];
  const saved = kit.saved_colours ?? [];
  if (!colours.length) return <p className="text-sm text-muted">{kit.logo_url ? t`No colours could be read from the logo.` : t`Add a logo to see its colours here.`}</p>;
  return <ul className="grid gap-2" aria-label={t`Colours from the logo`}>
    {colours.map((colour) => <li key={colour.hex} className="flex flex-wrap items-center gap-2">
      <span aria-hidden="true" className="h-8 w-8 shrink-0 rounded-control border border-line" style={{ background: rgbCss(colour.hex) }} />
      <span className="code-text text-sm text-ink">{colour.hex}</span>
      <span className={chip(colour.aa_text_on_white)}>{colour.aa_text_on_white ? t`AA text on white` : t`Low contrast on white`}</span>
      <span className={chip(colour.aa_text_on_dark)}>{colour.aa_text_on_dark ? t`AA text on dark` : t`Low contrast on dark`}</span>
      <button type="button" className="desk-button-ghost min-h-11 text-xs" aria-label={saved.includes(colour.hex) ? t`Saved ${ph({ hex: colour.hex })} to the brand colours` : t`Save ${ph({ hex: colour.hex })} to the brand colours`}
        disabled={disabled || saved.includes(colour.hex) || saved.length >= MAX_SAVED_COLOURS}
        onClick={() => onSave({ saved_colours: [...saved, colour.hex] })}>{saved.includes(colour.hex) ? t`Saved` : t`Save`}</button>
    </li>)}
  </ul>;
}

export function SavedColours({ kit, disabled, onSave }: { kit: SpaceBrandKit; disabled: boolean; onSave: Save }) {
  const [draft, setDraft] = useState("#006E63");
  const colours = kit.saved_colours ?? [];
  const full = colours.length >= MAX_SAVED_COLOURS;
  return <div className="grid gap-2">
    {colours.length ? <ul className="flex flex-wrap gap-2" aria-label={t`Saved colours`}>
      {colours.map((hex) => <li key={hex} className="flex items-center gap-1 rounded-control border border-line p-1">
        <span aria-hidden="true" className="h-6 w-6 rounded-control border border-line" style={{ background: rgbCss(hex) }} />
        <span className="code-text text-xs text-ink">{hex}</span>
        <button type="button" className="desk-button-ghost min-h-11 px-2 text-xs" disabled={disabled} aria-label={t`Remove ${hex}`}
          onClick={() => onSave({ saved_colours: colours.filter((item) => item !== hex) })}>{t`Remove`}</button>
      </li>)}
    </ul> : <p className="text-sm text-muted">{t`No saved colours yet. They appear under every colour field.`}</p>}
    <ColourInput label={t`New colour`} value={draft} disabled={disabled || full} onChange={(value) => value && setDraft(value)} />
    <button type="button" className="desk-button min-h-11" disabled={disabled || full || colours.includes(draft.toUpperCase())}
      onClick={() => onSave({ saved_colours: [...colours, draft.toUpperCase()] })}>{full ? t`Colour limit reached (${MAX_SAVED_COLOURS})` : t`Save this colour`}</button>
  </div>;
}

export function BrandFonts({ kit, disabled, onSave }: { kit: SpaceBrandKit; disabled: boolean; onSave: Save }) {
  const field = (key: "heading_font" | "body_font", label: string) => <label className="grid gap-1 text-xs font-semibold text-muted">
    <span>{label}</span>
    <select className="desk-input min-h-11" value={kit[key] ?? ""} disabled={disabled} onChange={(event) => onSave({ [key]: event.target.value })}>
      <option value="">{t`Not set`}</option>
      {STUDIO_FONTS.map((font) => <option key={font.family} value={font.family}>{font.label}</option>)}
      {kit[key] && !STUDIO_FONTS.some((font) => font.family === kit[key]) ? <option value={kit[key]}>{kit[key]}</option> : null}
    </select>
  </label>;
  return <div className="grid gap-2">{field("heading_font", t`Heading font`)}{field("body_font", t`Body font`)}</div>;
}
