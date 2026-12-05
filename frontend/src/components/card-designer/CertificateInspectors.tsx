// Inspector for the certificate pieces: signature, signature row, seal and serial number. No Canva lane owns this file.
import { t } from "@lingui/core/macro";

import type { Layer } from "./cardTypes";
import { ColourInput, NumberInput, SelectInput, Toggle } from "./inspectorFields";

type Props = { layer: Layer; disabled: boolean; onChange: (patch: Partial<Layer>) => void };

export function CertificatePieceInspector({ layer, disabled, onChange }: Props) {
  if (layer.kind === "certificate_id") {
    return <SelectInput label={t`Number shown`} value={layer.format ?? "full"} disabled={disabled}
      options={[{ value: "full", label: t`Full serial number` }, { value: "short", label: t`Short (first 8 characters)` }]}
      onChange={(format) => onChange({ format })} />;
  }
  if (layer.kind === "seal") {
    return <div className="grid gap-3">
      <SelectInput label={t`Seal style`} value={layer.style ?? "ring"} disabled={disabled}
        options={[{ value: "ring", label: t`Ring` }, { value: "scallop", label: t`Scalloped rosette` }, { value: "star", label: t`Star` }]}
        onChange={(style) => onChange({ style })} />
      <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Label in the middle`}</span>
        <input className="desk-input min-h-11" maxLength={24} value={layer.label ?? ""} disabled={disabled}
          onChange={(event) => onChange({ label: event.target.value })} /></label>
      <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Text around the ring (Latin letters)`}</span>
        <input className="desk-input min-h-11" maxLength={40} value={layer.ring_text ?? ""} disabled={disabled}
          onChange={(event) => onChange({ ring_text: event.target.value })} /></label>
      <div className="grid grid-cols-2 gap-2">
        <ColourInput label={t`Fill`} value={layer.fill} disabled={disabled} onChange={(fill) => fill && onChange({ fill })} />
        <ColourInput label={t`Line`} value={typeof layer.stroke === "string" ? layer.stroke : "#142C2A"} disabled={disabled}
          onChange={(stroke) => stroke && onChange({ stroke })} />
      </div>
    </div>;
  }
  const row = layer.kind === "signature_row";
  const slots = layer.slots ?? [1, 2];
  return <div className="grid gap-3">
    {row ? <fieldset className="grid gap-1" disabled={disabled}><legend className="text-xs font-semibold text-muted">{t`Signatories shown`}</legend>
      <div className="flex gap-3">{[1, 2, 3].map((slot) => <Toggle key={slot} label={t`Signatory ${slot}`} checked={slots.includes(slot)} disabled={disabled}
        onChange={(on) => { const next = on ? [...slots, slot].sort() : slots.filter((item) => item !== slot); if (next.length) onChange({ slots: next }); }} />)}</div>
      <NumberInput label={t`Gap between signatures`} unit="mm" value={layer.gap_mm ?? 10} min={4} max={40} disabled={disabled}
        onChange={(gap_mm) => onChange({ gap_mm })} /></fieldset>
      : <SelectInput label={t`Signatory`} value={String(layer.signatory_slot ?? 1)} disabled={disabled}
        options={[1, 2, 3].map((slot) => ({ value: String(slot), label: t`Signatory ${slot}` }))}
        onChange={(slot) => onChange({ signatory_slot: Number(slot) })} />}
    <p className="text-xs text-muted">{t`Names and titles come from the event's signatories. A signatory who has not consented is left out and the rest are spaced evenly.`}</p>
    <div className="flex flex-wrap gap-x-4">
      <Toggle label={t`Signature image`} checked={layer.show_image !== false} disabled={disabled} onChange={(show_image) => onChange({ show_image })} />
      <Toggle label={t`Name`} checked={layer.show_name !== false} disabled={disabled} onChange={(show_name) => onChange({ show_name })} />
      <Toggle label={t`Title`} checked={layer.show_title !== false} disabled={disabled} onChange={(show_title) => onChange({ show_title })} />
      <Toggle label={t`Rule above the name`} checked={layer.rule !== null} disabled={disabled}
        onChange={(on) => onChange({ rule: on ? { colour: "#142C2A", width_pt: 0.6 } : null })} />
    </div>
    <ColourInput label={t`Text colour`} value={layer.colour} disabled={disabled} onChange={(colour) => colour && onChange({ colour })} />
  </div>;
}
