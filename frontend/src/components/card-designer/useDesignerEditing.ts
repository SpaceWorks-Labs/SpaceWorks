// Everything the designer does to the current selection, as one place the canvas, the layer
// list, the inspector, the align toolbar and the keyboard all call. Each action is ONE undo step.
import { isQrKind } from "./qrKinds";
import { useCallback, useRef, useState } from "react";

import type { CardDocument, Layer, Side, SideName } from "./cardTypes";
import { round1 } from "./cardGeometry";
import type { RecordMode } from "./undoHistory";
import { alignLayers, distributeLayers, type AlignEdge, type DistributeAxis } from "./alignment";
import { minimumSize, moveSelection } from "./canvasMath";
import { copyLayers, duplicateLayers, pasteLayers } from "./clipboard";
import { addLayer, moveLayer, moveLayerTo, setGroupMeta } from "./designDocument";
import { restack, type StackOp } from "./stacking";
import { flipSelection, type FlipAxis } from "./flip";
import { applyStyle, styleOf, type CopiedStyle } from "./formatPainter";
import { copySideLayout, mirrorDecoration, otherSide } from "./sideCopy";
import { groupLayers, moveUnits, patchLayers, removeLayers, selectAll, selectedLayers, ungroupLayers,
  type Patches } from "./selection";

type Update = (change: (current: CardDocument) => CardDocument, record?: RecordMode) => void;

export function useDesignerEditing({ update, sideName, side, stock, selection, setSelection, canEdit, safeMm }: {
  update: Update; sideName: SideName; side: Side; stock: string; selection: string[];
  setSelection: (ids: string[]) => void; canEdit: boolean; /** The document's safe zone (guides.safe_mm). */ safeMm?: number;
}) {
  const clipboard = useRef<Layer[]>([]);
  /** The copied style (format painter): editor-only, kept across front and back. `sticky` paints every layer you select next. */
  const [painter, setPainter] = useState<{ style: CopiedStyle; sticky: boolean; from: string } | null>(null);
  const patch = useCallback((patches: Patches, record: RecordMode = true) =>
    update((current) => patchLayers(current, sideName, patches), record), [update, sideName]);
  const movable = () => moveUnits(selectedLayers(side, selection).filter((layer) => !layer.hidden))
    .filter((unit) => unit.every((layer) => !layer.locked)).flat();

  return {
    patch,
    /** One setting of one layer. Typing a line or dragging a colour is one undo step, not one per letter. */
    patchOne: (id: string, change: Partial<Layer>) => patch({ [id]: change }, "join"),
    selectAll: () => setSelection(selectAll(side)),
    clear: () => setSelection([]),
    add: (layer: Layer) => {
      let added = false;
      update((current) => {
        const next = addLayer(current, sideName, layer);
        added = next !== current;
        return next;
      });
      if (added) setSelection([layer.id]);
    },
    groupMeta: (id: string, change: Partial<{ name: string; locked: boolean; hidden: boolean }>) => update((current) => setGroupMeta(current, sideName, id, change)),
    reorderTo: (id: string, to: number) => update((current) => moveLayerTo(current, sideName, id, to)),
    reorder: (id: string, direction: "up" | "down") => update((current) => moveLayer(current, sideName, id, direction)),
    group: () => { if (selection.length > 1) update((current) => groupLayers(current, sideName, selection)); },
    ungroup: () => update((current) => ungroupLayers(current, sideName, selection)),
    remove: (ids = selection) => {
      update((current) => removeLayers(current, sideName, ids));
      setSelection(selection.filter((id) => !ids.includes(id) || side.layers.find((layer) => layer.id === id)?.locked));
    },
    duplicate: (ids = selection) => {
      if (!ids.length) return;
      let created: string[] = [];
      update((current) => { const result = duplicateLayers(current, sideName, ids); created = result.ids; return result.document; });
      if (created.length) setSelection(created);
    },
    copy: () => { clipboard.current = copyLayers(side.layers, selection); return clipboard.current.length; },
    canPaste: () => clipboard.current.length > 0,
    paste: () => {
      if (!clipboard.current.length) return;
      let created: string[] = [];
      let pasted: Layer[] = [];
      update((current) => {
        const result = pasteLayers(current, sideName, clipboard.current);
        created = result.ids;
        pasted = result.document[sideName].layers.filter((layer) => result.ids.includes(layer.id));
        return result.document;
      });
      // The next paste lands a further 2 mm along, like most editors.
      if (created.length) { clipboard.current = pasted; setSelection(created); }
    },
    nudge: (dx: number, dy: number) => {
      const layers = movable();
      if (layers.length) patch(moveSelection(side, layers, dx, dy, { gridMm: 1, free: true }).patches);
    },
    resizeBy: (dw: number, dh: number) => {
      const patches: Patches = {};
      for (const layer of selectedLayers(side, selection).filter((item) => !item.locked && !item.hidden)) {
        const min = minimumSize(layer, stock, side);
        const square = isQrKind(layer.kind);
        const maxH = side.page_height_mm - layer.y_mm;
        const maxW = side.page_width_mm - layer.x_mm;
        const w = Math.max(min.w, Math.min(square ? Math.min(maxW, maxH) : maxW, round1(layer.w_mm + (square ? dw || dh : dw))));
        const h = square ? w : Math.max(min.h, Math.min(maxH, round1(layer.h_mm + dh)));
        patches[layer.id] = { w_mm: w, h_mm: h };
      }
      patch(patches);
    },
    align: (edge: AlignEdge, toSafeArea: boolean) => patch(alignLayers(side, selection, edge, toSafeArea, safeMm)),
    distribute: (axis: DistributeAxis) => patch(distributeLayers(side, selection, axis)),
    setFlag: (flag: "locked" | "hidden", value: boolean) =>
      patch(Object.fromEntries(selection.map((id) => [id, { [flag]: value }]))),
    /** Lock (or hide) the whole selection, or undo it when every selected layer already is. */
    toggleFlag: (flag: "locked" | "hidden") => {
      const chosen = selectedLayers(side, selection);
      const value = !chosen.every((layer) => layer[flag]);
      patch(Object.fromEntries(chosen.map((layer) => [layer.id, { [flag]: value }])));
    },
    restack: (op: StackOp) => { if (selection.length) update((current) => restack(current, sideName, selection, op)); },
    flip: (axis: FlipAxis) => { if (selection.length) update((current) => flipSelection(current, sideName, selection, axis)); },
    /** Copy the appearance of the primary (last selected) layer. Returns whether it has any to copy. */
    copyStyle: (sticky = false) => {
      const source = side.layers.find((layer) => layer.id === selection[selection.length - 1]);
      const style = source ? styleOf(source) : null;
      setPainter(style && source ? { style, sticky, from: source.id } : null);
      return Boolean(style);
    },
    pasteStyle: (ids = selection) => { if (painter && ids.length) update((current) => applyStyle(current, sideName, ids, painter.style)); },
    canPasteStyle: () => painter !== null,
    painter,
    stopPainter: () => setPainter(null),
    setPainterSticky: (sticky: boolean) => setPainter((current) => (current ? { ...current, sticky } : current)),
    /** "Copy front layout to back" (or the other way): one undo step. */
    copyLayoutToOtherSide: () => { update((current) => copySideLayout(current, sideName)); setSelection([]); },
    /** "Mirror front decoration on back": background and decorative layers, mirrored left to right. */
    mirrorDecorationToOtherSide: () => { update((current) => mirrorDecoration(current, sideName)); setSelection([]); },
    /** Turn the back on, blank or from the front (its layout copied, or its decoration mirrored): one undo step. */
    enableBack: (mode: "blank" | "copy" | "mirror") => update((current) => {
      const on: CardDocument = { ...current, back_enabled: true };
      return mode === "copy" ? copySideLayout(on, "front") : mode === "mirror" ? mirrorDecoration(on, "front") : on;
    }),
    otherSide: otherSide(sideName),
    canEdit,
  };
}

export type DesignerEditing = ReturnType<typeof useDesignerEditing>;
