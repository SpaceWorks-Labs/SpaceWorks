import { ph, plural, t } from "@lingui/core/macro";
import { QuantityStepper } from "../staff/QuantityStepper";
import type { ReturnCounts, ReturnLine } from "./kioskReturns";

/** How many of each item came back. Nothing is filled in for the operator (decision 2207): "Everything came back" is
 *  a choice they make. The server returns individually tracked tools whole at the kiosk, so those are one tick. */
export function KioskReturnLines({ lines, counts, onChange, disabled }: {
  lines: ReturnLine[]; counts: ReturnCounts; onChange: (counts: ReturnCounts) => void; disabled?: boolean;
}) {
  if (!lines.length) return null;
  const set = (id: number, value: string) => onChange({ ...counts, [id]: value });
  return <fieldset className="grid min-w-0 gap-3 rounded-xl border border-line p-4" disabled={disabled}>
    <legend className="px-1 text-sm font-medium text-ink">{t`What came back`}</legend>
    {lines.map(line => <div key={line.item_id} className="grid min-w-0 gap-1 [overflow-wrap:anywhere]">
      {line.requires_asset_qr ? <>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" checked={counts[line.item_id] === String(line.left)}
            onChange={event => set(line.item_id, event.target.checked ? String(line.left) : "0")} />
          {plural(ph({ left: line.left }), { one: `${ph({ label: line.label })}: it came back`, other: `${ph({ label: line.label })}: all # came back` })}
        </label>
        {line.left > 1 ? <p className="text-sm text-muted">{t`To return only some of these tools, use the staff console.`}</p> : null}
      </> : <label className="grid gap-1 text-sm">{t`${ph({ label: line.label })}: returned, of ${ph({ left: line.left })} still out`}
        <QuantityStepper required max={line.left} value={counts[line.item_id] ?? ""} onValueChange={value => set(line.item_id, value)} /></label>}
    </div>)}
    <button type="button" className="desk-button justify-self-start"
      onClick={() => onChange(Object.fromEntries(lines.map(line => [line.item_id, String(line.left)])))}>{t`Everything came back`}</button>
    <p className="text-sm text-muted">{t`Enter 0 for anything still out. Record damaged or lost items in the staff console.`}</p>
  </fieldset>;
}
