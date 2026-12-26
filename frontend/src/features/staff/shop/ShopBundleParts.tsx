import { ph, t } from "@lingui/core/macro";
import { Plus, X } from "lucide-react";
import { NumberInput } from "../../../components/ui/NumberInput";

export type BundlePart = { variant_id: number; quantity: number };
export type PartChoice = { id: number; label: string };

/** A kit's parts: selling the kit takes each part's stock (with bundle mode on). */
export function ShopBundleParts({ parts, choices, bundleMode, onBundleMode, onChange }: {
  parts: BundlePart[]; choices: PartChoice[]; bundleMode: boolean; onBundleMode: (on: boolean) => void; onChange: (parts: BundlePart[]) => void;
}) {
  const set = (index: number, patch: Partial<BundlePart>) => onChange(parts.map((part, at) => at === index ? { ...part, ...patch } : part));
  return <fieldset className="grid gap-3">
    <legend className="title-section mb-2">{t`Kit parts`}</legend>
    <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={bundleMode}
      onChange={event => onBundleMode(event.target.checked)} />{t`Take each part's stock when this kit sells`}</label>
    {bundleMode ? <>
      {parts.map((part, index) => <div key={index} className="flex flex-wrap items-end gap-2">
        <label className="grid min-w-0 flex-1 basis-56 gap-1 text-sm font-semibold">{t`Part`}<select className="desk-input min-h-11 font-normal" value={part.variant_id || ""} onChange={event => set(index, { variant_id: Number(event.target.value) })}>
            <option value="">{t`Choose an item`}</option>
            {choices.map(choice => <option key={choice.id} value={choice.id}>{choice.label}</option>)}</select></label>
        <label className="grid gap-1 text-sm font-semibold">{t`Quantity`}<NumberInput className="desk-input min-h-11 w-24 font-normal" min={1} step={1}
          value={part.quantity} onChange={quantity => set(index, { quantity })} /></label>
        <button type="button" className="desk-button-ghost min-h-11 min-w-11 px-0" aria-label={t`Remove part ${ph({ number: index + 1 })}`}
          onClick={() => onChange(parts.filter((_, at) => at !== index))}><X aria-hidden="true" size={18} /></button>
      </div>)}
      <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => onChange([...parts, { variant_id: 0, quantity: 1 }])}>
        <Plus aria-hidden="true" size={18} />{t`Add a part`}</button>
    </> : null}
  </fieldset>;
}
