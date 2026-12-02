// The bar above the canvas: align, distribute, stack order, group, lock and hide. Align works on one layer
// (to the card) or several (to their bounds); "To safe area" aligns to the document's safe zone instead.
import { t } from "@lingui/core/macro";
import { useState } from "react";
import { AlignCenterHorizontal, AlignCenterVertical, AlignEndHorizontal, AlignEndVertical,
  AlignHorizontalDistributeCenter, AlignStartHorizontal, AlignStartVertical, AlignVerticalDistributeCenter, ArrowDownToLine,
  ArrowUpToLine, ChevronDown, ChevronUp, EyeOff, FlipHorizontal2, FlipVertical2, Group, Hand, Lock, PaintbrushVertical,
  Paintbrush, Columns2, Ungroup, type LucideIcon } from "lucide-react";

import type { CardDocument, Side, SideName } from "./cardTypes";
import { toolbarGroups } from "./studioRegistry/toolbar";
import { alignLabel, type AlignEdge } from "./alignment";
import { moveUnits, selectedLayers } from "./selection";
import type { StackOp } from "./stacking";
import type { DesignerEditing } from "./useDesignerEditing";

const ALIGN: { edge: AlignEdge; icon: LucideIcon }[] = [
  { edge: "left", icon: AlignStartVertical }, { edge: "centre", icon: AlignCenterVertical },
  { edge: "right", icon: AlignEndVertical }, { edge: "top", icon: AlignStartHorizontal },
  { edge: "middle", icon: AlignCenterHorizontal }, { edge: "bottom", icon: AlignEndHorizontal },
];
const tool = "desk-button-ghost min-h-11 min-w-11 px-2 disabled:opacity-40";
const Divider = () => <span aria-hidden="true" className="mx-1 h-6 w-px bg-line" />;

function stackButtons(): { op: StackOp; icon: LucideIcon; label: string }[] {
  return [
    { op: "front", icon: ArrowUpToLine, label: t`Bring to front (Shift + Ctrl or Cmd + ])` },
    { op: "forward", icon: ChevronUp, label: t`Bring forward (Ctrl or Cmd + ])` },
    { op: "backward", icon: ChevronDown, label: t`Send backward (Ctrl or Cmd + [)` },
    { op: "back", icon: ArrowDownToLine, label: t`Send to back (Shift + Ctrl or Cmd + [)` },
  ];
}

export function CanvasToolbar({ side, selection, editing, document, sideName = "front", handTool = false, onHandTool, both = false, onBoth, onSide, frontOnly = false }: {
  /** A ticket or pass has no back: no "Add a back" choices. */ frontOnly?: boolean;
  side: Side; selection: string[]; editing: DesignerEditing; document?: CardDocument; sideName?: SideName;
  /** The Hand tool (drag pans the zoomed card). */ handTool?: boolean; onHandTool?: (on: boolean) => void;
  /** Show front and back side by side. */ both?: boolean; onBoth?: (on: boolean) => void;
  /** Switch the side being edited (after "Add a back"). */ onSide?: (side: SideName) => void;
}) {
  const [toSafe, setToSafe] = useState(false);
  const layers = selectedLayers(side, selection).filter((layer) => !layer.hidden);
  const units = moveUnits(layers);
  const canMove = editing.canEdit && units.some((unit) => unit.every((layer) => !layer.locked));
  const target = toSafe ? "safe" : units.length > 1 ? "selection" : "card";
  const any = editing.canEdit && selection.length > 0;
  const painter = editing.painter;
  const allLocked = selection.length > 0 && selectedLayers(side, selection).every((layer) => layer.locked);
  return <div className="grid gap-x-3 gap-y-1">
    <div role="toolbar" aria-label={t`Arrange`} className="flex flex-wrap items-center gap-1">
      {ALIGN.map(({ edge, icon: Icon }) => <button key={edge} type="button" className={tool} disabled={!canMove}
        aria-label={alignLabel(edge, target)} title={alignLabel(edge, target)}
        onClick={() => editing.align(edge, toSafe)}><Icon size={18} aria-hidden="true" /></button>)}
      <Divider />
      <button type="button" className={tool} disabled={!canMove || units.length < 3} title={t`Space evenly across`}
        aria-label={t`Space evenly across (three or more)`} onClick={() => editing.distribute("horizontal")}>
        <AlignHorizontalDistributeCenter size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!canMove || units.length < 3} title={t`Space evenly down`}
        aria-label={t`Space evenly down (three or more)`} onClick={() => editing.distribute("vertical")}>
        <AlignVerticalDistributeCenter size={18} aria-hidden="true" /></button>
      <Divider />
      {stackButtons().map(({ op, icon: Icon, label }) => <button key={op} type="button" className={tool} disabled={!any}
        aria-label={label} title={label} onClick={() => editing.restack(op)}><Icon size={18} aria-hidden="true" /></button>)}
      <Divider />
      <button type="button" className={tool} disabled={!editing.canEdit || selection.length < 2} title={t`Group (Ctrl or Cmd + G)`}
        aria-label={t`Group the selection`} onClick={editing.group}><Group size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!editing.canEdit || !layers.some((layer) => layer.group)}
        title={t`Ungroup (Shift + Ctrl or Cmd + G)`} aria-label={t`Ungroup`} onClick={editing.ungroup}>
        <Ungroup size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!any} aria-pressed={allLocked}
        title={t`Lock or unlock (Shift + Ctrl or Cmd + L)`} aria-label={t`Lock the selection`} onClick={() => editing.toggleFlag("locked")}>
        <Lock size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!any}
        title={t`Hide (Shift + Ctrl or Cmd + H); show it again from the Layers list`} aria-label={t`Hide the selection`}
        onClick={() => editing.toggleFlag("hidden")}><EyeOff size={18} aria-hidden="true" /></button>
      <label className="flex min-h-11 items-center gap-2 px-1 text-sm text-ink">
        <input type="checkbox" className="h-5 w-5 accent-[rgb(var(--color-accent-ink))]" checked={toSafe}
          onChange={(event) => setToSafe(event.target.checked)} />
        {t`To safe area`}</label>
    </div>
    <div role="toolbar" aria-label={t`Mirror and copy style`} className="flex flex-wrap items-center gap-1">
      <button type="button" className={tool} disabled={!any} title={t`Mirror left to right (Shift + Alt + H). Text, QR codes and barcodes only move.`}
        aria-label={t`Mirror the selection left to right`} onClick={() => editing.flip("horizontal")}><FlipHorizontal2 size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!any} title={t`Mirror top to bottom (Shift + Alt + V)`}
        aria-label={t`Mirror the selection top to bottom`} onClick={() => editing.flip("vertical")}><FlipVertical2 size={18} aria-hidden="true" /></button>
      <Divider />
      <button type="button" className={tool} disabled={selection.length === 0} aria-pressed={Boolean(painter)}
        title={t`Copy style (Ctrl or Cmd + Alt + C). Double-click to keep painting.`} aria-label={t`Copy the style of the selected layer`}
        onClick={() => editing.copyStyle()} onDoubleClick={() => editing.copyStyle(true)}><Paintbrush size={18} aria-hidden="true" /></button>
      <button type="button" className={tool} disabled={!any || !painter} title={t`Paste style (Ctrl or Cmd + Alt + V)`}
        aria-label={t`Paste the copied style onto the selection`} onClick={() => editing.pasteStyle()}><PaintbrushVertical size={18} aria-hidden="true" /></button>
      {painter ? <label className="flex min-h-11 items-center gap-2 px-1 text-sm text-ink">
        <input type="checkbox" className="h-5 w-5 accent-[rgb(var(--color-accent-ink))]" checked={painter.sticky}
          onChange={(event) => editing.setPainterSticky(event.target.checked)} />{t`Keep painting`}</label> : null}
      <Divider />
      <button type="button" className={tool} aria-pressed={handTool} title={t`Hand: drag the zoomed card to pan (Space + drag works too)`}
        aria-label={t`Hand tool, pan the card`} onClick={() => onHandTool?.(!handTool)}><Hand size={18} aria-hidden="true" /></button>
      {document?.back_enabled && onBoth ? <button type="button" className={tool} aria-pressed={both} title={t`Show the front and the back side by side`}
        aria-label={t`Show both sides`} onClick={() => onBoth(!both)}><Columns2 size={18} aria-hidden="true" /></button> : null}
      {document && document.kind !== "certificate" && !frontOnly && !document.back_enabled && editing.canEdit ? <>
        <span className="px-1 text-sm text-muted">{t`Add a back:`}</span>
        {([["blank", t`Blank`], ["copy", t`Copy of the front layout`], ["mirror", t`Front decoration, mirrored`]] as const).map(([mode, label]) =>
          <button key={mode} type="button" className="desk-button-ghost min-h-11 px-2 text-sm"
            onClick={() => { editing.enableBack(mode); onSide?.("back"); }}>{label}</button>)}
      </> : null}
      {document?.back_enabled && editing.canEdit ? <>
        <button type="button" className="desk-button-ghost min-h-11 px-2 text-sm" onClick={editing.copyLayoutToOtherSide}>
          {sideName === "front" ? t`Copy layout to back` : t`Copy layout to front`}</button>
        <button type="button" className="desk-button-ghost min-h-11 px-2 text-sm" onClick={editing.mirrorDecorationToOtherSide}>
          {sideName === "front" ? t`Mirror decoration on back` : t`Mirror decoration on front`}</button>
      </> : null}
      {toolbarGroups().map(({ id, Component }) => <Component key={id} side={side} selection={selection} editing={editing} document={document} sideName={sideName} />)}
    </div>
  </div>;
}
