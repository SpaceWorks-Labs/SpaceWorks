// The Elements rail panel and the Add-panel group "Shapes and frames": lines and arrows, dividers, frames, corner accents,
// bands, badges (every preset is a group of ordinary layers, inserted as ONE undo step) and the side pattern.
import { t } from "@lingui/core/macro";
import { useState } from "react";

import type { AddMenuProps, PanelProps } from "./studioRegistry/types";
import { insertPreset, PRESETS, type PresetGroup } from "./elementPresets";
import { withSide } from "./designDocument";
import { PatternControls } from "./PatternControls";

const GROUPS = (): { id: PresetGroup; title: string }[] => [
  { id: "lines", title: t`Lines and dividers` }, { id: "frames", title: t`Frames and corners` },
  { id: "bands", title: t`Bands` }, { id: "badges", title: t`Badges and seals` }];

const tile = "grid min-h-11 place-items-center rounded-control border border-line bg-panel px-2 py-2 text-xs font-semibold text-ink hover:border-accent-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:border-line disabled:bg-surface disabled:text-muted";

export function ElementsPanel({ document, sideName, update, readOnly }: PanelProps) {
  const [refused, setRefused] = useState(false);
  const side = document[sideName];
  function add(id: string) {
    let added = 0;
    update((current) => { const result = insertPreset(current, sideName, id); added = result.ids.length; return result.document; });
    setRefused(added === 0);
  }
  return <div className="grid gap-4">
    {readOnly ? <p className="text-sm text-muted">{t`You can view this design but not change it.`}</p> : null}
    {refused ? <p role="alert" className="text-sm text-warn-ink">{t`This side has no room for that many more layers.`}</p> : null}
    {GROUPS().map((group) => <section key={group.id} className="grid gap-2" aria-label={group.title}>
      <h3 className="text-xs font-bold uppercase tracking-wide text-muted">{group.title}</h3>
      <div className="grid grid-cols-2 gap-2">
        {PRESETS.filter((preset) => preset.group === group.id).map((preset) => <button key={preset.id} type="button" className={tile}
          disabled={readOnly} onClick={() => add(preset.id)}>{preset.label()}</button>)}
      </div>
    </section>)}
    <section className="grid gap-2" aria-label={t`Pattern on this side`}>
      <h3 className="text-xs font-bold uppercase tracking-wide text-muted">{t`Pattern on this side`}</h3>
      <PatternControls label={t`Pattern behind the layers`} value={side.pattern} disabled={readOnly} width={side.page_width_mm} height={side.page_height_mm}
        onChange={(pattern) => update((current) => withSide(current, sideName, (value) => ({ ...value, pattern })))} />
    </section>
  </div>;
}

/** The single-layer presets as tiles in the Add panel (the grouped ones live in the Elements panel). */
export function ShapesAndFrames({ side, stock, readOnly, full, onAdd }: AddMenuProps) {
  if (readOnly) return null;
  const context = { side, stock, safe: 3 };
  return <div className="grid grid-cols-2 gap-2">
    {PRESETS.filter((preset) => preset.single).map((preset) => <button key={preset.id} type="button" className={tile} disabled={full}
      onClick={() => preset.build(context).forEach(onAdd)}>{preset.label()}</button>)}
  </div>;
}
