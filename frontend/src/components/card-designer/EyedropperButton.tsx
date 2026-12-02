// Colour tools shared by every colour field: the document-colour swatch row (K2) and the eyedropper button (K1). The studio
// mounts `ColourToolsProvider` once (value: the document's colours and, optionally, a way to fetch the exact-proof PNG); a
// colour field outside it simply shows neither.
import { t } from "@lingui/core/macro";
import { Pipette } from "lucide-react";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";

import type { DocumentColour } from "./documentColours";
import { hasNativeEyeDropper, moveCrosshair, pickColour, sampleImage } from "./eyedropper";
import { rgbCss } from "./studioMath";

export type ColourTools = { colours: DocumentColour[]; /** Fetch the card as a PNG (the exact server proof) for "Pick from the card". */ proof?: () => Promise<Blob> };
const ColourToolsContext = createContext<ColourTools | null>(null);

export function ColourToolsProvider({ value, children }: { value: ColourTools; children: ReactNode }) {
  return <ColourToolsContext.Provider value={value}>{children}</ColourToolsContext.Provider>;
}
export const useColourTools = () => useContext(ColourToolsContext);

/** Colours the design already uses, as one-click swatches (a second row under the brand colours). */
export function DocumentColourRow({ label, value, onPick, disabled }: {
  label: string; value: string | null | undefined; onPick: (hex: string) => void; disabled?: boolean;
}) {
  const tools = useColourTools();
  if (!tools?.colours.length) return null;
  return <div role="group" aria-label={t`${label}: colours in this design`} className="flex flex-wrap gap-1">
    {tools.colours.slice(0, 12).map((colour) => <button key={colour.hex} type="button" disabled={disabled}
      title={t`Used ${colour.count} times in this design`} aria-label={`${colour.hex} (${colour.count})`}
      aria-pressed={value?.toUpperCase() === colour.hex} onClick={() => onPick(colour.hex)}
      className={`h-7 w-7 rounded-control border focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus disabled:opacity-40 ${value?.toUpperCase() === colour.hex ? "border-accent-ink ring-2 ring-accent-ink" : "border-line"}`}
      style={{ background: rgbCss(colour.hex) }} />)}
  </div>;
}

/** "Pick from the card": the exact-proof PNG on a canvas; click, or arrow keys and Enter, to take a pixel. */
export function CardSampler({ proof, onPick, onClose }: { proof: () => Promise<Blob>; onPick: (hex: string) => void; onClose: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [point, setPoint] = useState({ x: 0, y: 0 });
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    proof().then(async (blob) => {
      const bitmap = await createImageBitmap(blob);
      const element = canvas.current;
      const context = element?.getContext("2d", { willReadFrequently: true });
      if (!alive || !element || !context) return;
      element.width = bitmap.width; element.height = bitmap.height;
      context.drawImage(bitmap, 0, 0);
      setSize({ width: bitmap.width, height: bitmap.height });
      setPoint({ x: Math.floor(bitmap.width / 2), y: Math.floor(bitmap.height / 2) });
      element.focus();
    }).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [proof]);
  const take = (x: number, y: number) => {
    const context = canvas.current?.getContext("2d");
    const hex = context ? sampleImage(context, x, y) : null;
    if (hex) onPick(hex);
  };
  return <div role="dialog" aria-label={t`Pick a colour from the card`} className="grid w-full basis-full gap-2 rounded-control border border-line bg-panel p-2">
    <p className="text-xs text-muted">{t`Click the card, or use the arrow keys and press Enter. Escape closes.`}</p>
    {failed ? <p role="alert" className="text-sm text-warn-ink">{t`The card preview could not be loaded.`}</p> : null}
    <div className="relative max-h-72 overflow-auto">
      <canvas ref={canvas} tabIndex={0} aria-label={t`Card preview to pick a colour from`} className="max-w-full cursor-crosshair"
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          take(((event.clientX - box.left) / box.width) * size.width, ((event.clientY - box.top) / box.height) * size.height);
        }}
        onKeyDown={(event) => {
          if (event.key === "Escape") onClose();
          else if (event.key === "Enter") take(point.x, point.y);
          else if (event.key.startsWith("Arrow")) { event.preventDefault(); setPoint(moveCrosshair(point, event.key, event.shiftKey, size.width, size.height)); }
        }} />
      {size.width ? <span aria-hidden="true" className="pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white outline outline-1 outline-black"
        style={{ left: `${(point.x / size.width) * 100}%`, top: `${(point.y / size.height) * 100}%` }} /> : null}
    </div>
    <button type="button" className="desk-button-ghost min-h-11" onClick={onClose}>{t`Close`}</button>
  </div>;
}

/** The eyedropper next to a colour field: the browser's own when it has one, else the card sampler (needs `proof`). */
export function EyedropperButton({ onPick, disabled, label }: { onPick: (hex: string) => void; disabled?: boolean; label: string }) {
  const tools = useColourTools();
  const [sampling, setSampling] = useState(false);
  const native = hasNativeEyeDropper();
  if (!native && !tools?.proof) return null;
  return <>
    <button type="button" disabled={disabled} className="desk-button-ghost min-h-11 min-w-11" aria-label={t`${label}: pick a colour from the screen`}
      title={t`Eyedropper`} onClick={async () => {
        if (!native) { setSampling(true); return; }
        const hex = await pickColour();
        if (hex) onPick(hex);
      }}><Pipette size={16} aria-hidden="true" /></button>
    {sampling && tools?.proof ? <CardSampler proof={tools.proof} onClose={() => setSampling(false)}
      onPick={(hex) => { setSampling(false); onPick(hex); }} /> : null}
  </>;
}
