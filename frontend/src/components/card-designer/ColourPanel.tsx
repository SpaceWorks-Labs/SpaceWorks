// The Colours rail panel (K1-K3): every colour the design uses on BOTH sides, the eyedropper, and "Replace everywhere" (one undo
// step). The same colour list feeds the swatch row under every colour field through ColourToolsProvider.
import { ph, plural, t } from "@lingui/core/macro";
import { useCallback, useMemo, useState } from "react";

import { formatLocale } from "../../lib/format";
import { collectColours } from "./documentColours";
import { exactPreview } from "./designerHistoryApi";
import { ColourToolsProvider, EyedropperButton } from "./EyedropperButton";
import { ColourInput, Toggle } from "./inspectorFields";
import { replaceColour } from "./replaceColour";
import { rgbCss } from "./studioMath";
import type { PanelProps } from "./studioRegistry/types";

export function ColourPanel({ design, document, sideName, update, readOnly }: PanelProps) {
  const colours = useMemo(() => collectColours(document), [document]);
  const [source, setSource] = useState<string | null>(null);
  const [target, setTarget] = useState<string | null>(null);
  const [thisSide, setThisSide] = useState(false);
  const [note, setNote] = useState("");
  const proof = useCallback(() => exactPreview(design.id, document, sideName, { format: "png", longNames: false, dpi: 150 }),
    [design.id, document, sideName]);
  const sides = (hex: string) => {
    const where = colours.find((colour) => colour.hex === hex)?.where ?? [];
    const names = [...new Set(where.map((item) => item.side))].map((side) => side === "front" ? t`front` : side === "back" ? t`back` : t`watermark`);
    return new Intl.ListFormat(formatLocale()).format(names);
  };
  function apply() {
    if (!source || !target) return;
    let changed = 0;
    update((current) => { const result = replaceColour(current, source, target, thisSide ? { side: sideName } : {}); changed = result.changed; return result.document; });
    setNote(changed ? plural(changed, {
      one: `Replaced # use of ${source} with ${target}. Undo takes it back in one step.`,
      other: `Replaced # uses of ${source} with ${target}. Undo takes it back in one step.`,
    }) : t`Nothing changed.`);
    setSource(target);
  }
  return <ColourToolsProvider value={{ colours, proof: design.id > 0 ? proof : undefined }}>
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="min-w-0 flex-1 text-xs text-muted">{t`Colours in this design, front and back.`}</p>
        <EyedropperButton label={t`Colours panel`} onPick={setSource} />
      </div>
      {colours.length ? <ul className="grid gap-1" aria-label={t`Colours in this design`}>
        {colours.map((colour) => <li key={colour.hex}>
          <button type="button" aria-pressed={source === colour.hex} onClick={() => { setSource(colour.hex); setNote(""); }}
            className={`flex min-h-11 w-full items-center gap-2 rounded-control border px-2 text-left text-sm focus-visible:outline-2 focus-visible:outline-focus ${source === colour.hex ? "border-accent-ink bg-panel" : "border-line"}`}>
            <span aria-hidden="true" className="h-6 w-6 shrink-0 rounded-control border border-line" style={{ background: rgbCss(colour.hex) }} />
            <span className="code-text">{colour.hex}</span>
            <span className="ml-auto text-xs text-muted">{plural(ph({ colourCount: colour.count }), { one: `# use on ${ph({ sides: sides(colour.hex) })}`, other: `# uses on ${ph({ sides: sides(colour.hex) })}` })}</span>
          </button>
        </li>)}
      </ul> : <p className="text-sm text-muted">{t`No colours yet.`}</p>}
      {source && !readOnly ? <div className="grid gap-2 rounded-control border border-line p-2">
        <p className="text-sm font-semibold text-ink">{t`Replace ${source} everywhere`}</p>
        <ColourInput label={t`New colour`} value={target} onChange={setTarget} />
        <Toggle label={t`This side only`} checked={thisSide} onChange={setThisSide} />
        <button type="button" className="desk-button min-h-11" disabled={!target || target.toUpperCase() === source} onClick={apply}>{t`Replace everywhere`}</button>
      </div> : null}
      <p role="status" className="text-sm text-ink empty:sr-only">{note}</p>
    </div>
  </ColourToolsProvider>;
}
