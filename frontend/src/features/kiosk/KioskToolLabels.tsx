import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import QrScanner from "../../components/ui/QrScanner";
import { LiveStatus } from "../../components/ui/LiveStatus";

/** Why the issue is blocked while tracked tools still need their own label; undefined once every one is scanned. */
export const toolLabelsReason = (required: number, scanned: number) => scanned === required ? undefined
  : scanned > required ? plural(ph({ extra: scanned - required }), { one: "Remove # tool label to continue: this handover needs fewer.", other: "Remove # tool labels to continue: this handover needs fewer." })
  : plural(ph({ missing: required - scanned }), { one: "Scan the label of # more tool to continue.", other: "Scan the labels of # more tools to continue." });

/** Scan-and-list for tools tracked one by one: the server refuses the issue without each tool's own label. */
export function KioskToolLabels({ required, labels, onChange, disabled }: {
  required: number; labels: string[]; onChange: (update: (labels: string[]) => string[]) => void; disabled?: boolean;
}) {
  const [typed, setTyped] = useState("");
  const [camera, setCamera] = useState(false);
  const [repeated, setRepeated] = useState(false);
  const group = useRef<HTMLFieldSetElement>(null);
  const full = labels.length >= required;
  const wasFull = useRef(full);
  // The last label removes the field that had the focus, so the focus moves to the list it filled.
  useEffect(() => {
    if (full && !wasFull.current) { setCamera(false); group.current?.focus(); }
    wasFull.current = full;
  }, [full]);
  function add(value: string) {
    const label = value.trim();
    if (label) setRepeated(labels.includes(label));
    if (label) onChange(current => current.includes(label) || current.length >= required ? current : [...current, label]);
    setTyped("");
  }
  const progress = t`Tool labels scanned: ${ph({ scanned: labels.length })} of ${ph({ required })}`;
  return <fieldset ref={group} tabIndex={-1} className="grid min-w-0 gap-3 rounded-xl border border-line p-4" disabled={disabled}>
    <legend className="px-1 text-sm font-medium text-ink">{t`Tool labels`}</legend>
    <LiveStatus className="text-sm text-muted">{progress}{repeated ? ` ${t`This label is already in the list.`}` : ""}</LiveStatus>
    {full ? null : <div className="flex flex-wrap items-end gap-3">
      {/* A handheld scanner ends with Enter: it adds the label instead of sending the whole handover. */}
      <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm">{t`Tool label`}<input className="desk-input code-text w-full" autoComplete="off" value={typed}
        onChange={event => setTyped(event.target.value)} onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); add(typed); } }} /></label>
      <button type="button" className="desk-button" disabled={!typed.trim()} onClick={() => add(typed)}>{t`Add label`}</button>
      <button type="button" className="desk-button" onClick={() => setCamera(true)}>{t`Scan with the camera`}</button>
    </div>}
    {labels.length ? <ul className="grid gap-2">{labels.map(label => <li key={label} className="flex flex-wrap items-center justify-between gap-2 text-sm [overflow-wrap:anywhere]">{label}
      <button type="button" className="desk-button-ghost" onClick={() => { setRepeated(false); onChange(current => current.filter(value => value !== label)); }}>{t`Remove`}<span className="sr-only"> {label}</span></button></li>)}</ul> : null}
    {camera && !full ? <QrScanner onScan={add} onClose={() => setCamera(false)} feedback={<LiveStatus>{progress}{repeated ? ` ${t`This label is already in the list.`}` : ""}</LiveStatus>} /> : null}
  </fieldset>;
}
