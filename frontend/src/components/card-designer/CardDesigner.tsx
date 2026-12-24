// The free card designer: one design (member cards, an ID programme, event cards or tickets).
// Edits are drafts saved as you go; publishing (or approval) decides what cards print.
import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useCallback, useMemo, useRef, useState } from "react";

import { ErrorBlock } from "../ui/ErrorBlock";
import type { CardDesign, SideName } from "./cardTypes";
import { CardCanvas } from "./CardCanvas";
import { CanvasToolbar } from "./CanvasToolbar";
import { stepZoom, type Zoom } from "./canvasMath";
import { DesignActions } from "./DesignActions";
import { addRulerLine, layerName } from "./designDocument";
import { DesignerSidePanel, type Panel } from "./DesignerSidePanel";
import { DesignToolbar, type ViewOptions } from "./DesignToolbar";
import { CanvasBar, StudioRail } from "./StudioChrome";
import { useCardDesignQuery } from "./designerApi";
import { useHolderCutout, useHolderValues } from "./designerHistoryApi";
import { GuideLockContext } from "./guideLock";
import { forDomain, isFrontOnly } from "./frontOnly";
import { guidesOf } from "./GuidesOverlay";
import type { Ruler } from "./useGuideDrag";
import { LayerInspector } from "./LayerInspector";
import type { PickModifiers } from "./LayerList";
import { holderPhotoState, SAMPLE_PHOTO } from "./photoVariant";
import { designIssues } from "./designIssues";
import { issueCount } from "./preflight";
import { previewLabel, previewValues, type PreviewPerson } from "./previewPerson";
import { clickSelection, pruneSelection } from "./selection";
import { SelectionInspector } from "./SelectionInspector";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { useCardDesign } from "./useCardDesign";
import { useCardFonts } from "./useCardFonts";
import { ModeSwitch, useStudioMode } from "./ModeSwitch";
import { Modal } from "../ui/Modal";
import { PreflightPanel } from "./PreflightPanel";
import { QuickPanel } from "./QuickPanel";
import { StudioTemplates } from "./StudioTemplates";
import { useDesignerEditing } from "./useDesignerEditing";
import { useDesignerKeys } from "./useDesignerKeys";
import { LogoLoader } from "../LogoLoader";
import { useLayoutMedia } from "../layouts/useLayoutMedia";
import { BrandKitProvider } from "./brandKit";
import { collectColours } from "./documentColours";
import { exactPreview } from "./designerHistoryApi";
import { ColourToolsProvider } from "./EyedropperButton";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../ui/LiveStatus";

export function CardDesigner({ designId, canEdit, title, makerspaceId, initialPerson }: { designId: number; canEdit: boolean; title?: string; makerspaceId?: number;
  /** Who the preview starts as (the owner's sample, a long name...); defaults to the short sample. */ initialPerson?: PreviewPerson }) {
  const query = useCardDesignQuery(designId);
  if (query.isLoading) return <LogoLoader size={48} className="min-h-96 py-3" />;
  if (query.isError || !query.data) return <ErrorBlock error={query.error} resource={t`card design`} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  return <DesignerBody key={query.data.id} design={query.data} canEdit={canEdit} title={title} makerspaceId={makerspaceId ?? query.data.makerspace_id} initialPerson={initialPerson} />;
}

function DesignerBody({ design, canEdit, title, makerspaceId, initialPerson }: { design: CardDesign; canEdit: boolean; title?: string; makerspaceId?: number; initialPerson?: PreviewPerson }) {
  const working = useCardDesign(design, canEdit);
  const { update } = working;
  // A ticket or pass is one-sided: an older two-sided one shows (and saves) as front only.
  const frontOnly = isFrontOnly(design.domain);
  const document = useMemo(() => forDomain(working.document, design.domain), [working.document, design.domain]);
  const scope = useRef<HTMLElement>(null);
  const [rawView, setView] = useState<ViewOptions>({ side: "front", showGrid: false, gridMm: 1, showRulers: true });
  // Turning the back off (or undoing its creation) while it is shown falls back to the front.
  const view: ViewOptions = rawView.side === "back" && !document.back_enabled ? { ...rawView, side: "front" } : rawView;
  const [person, setPerson] = useState<PreviewPerson>(initialPerson ?? { kind: "short" });
  const [rawSelection, setSelection] = useState<string[]>([]);
  const [panel, setPanel] = useState<Panel>("add");
  const [zoom, setZoom] = useState<Zoom>("fit");
  const [shortcuts, setShortcuts] = useState(false);
  const [handTool, setHandTool] = useState(false);
  const [guidesLocked, setGuidesLocked] = useState(false);
  const [chosenMode, changeMode] = useStudioMode();
  // Phones get a preview with Quick edits only (colours, text, paper): no free-canvas dragging on a small touch screen.
  const phone = useLayoutMedia("(max-width: 639px)");
  const mode = phone ? "quick" : chosenMode;
  const [assetColours, setAssetColours] = useState<Record<string, string>>({});
  const changeView = (next: ViewOptions) => { if (next.side !== view.side) setSelection([]); setView(next); };
  const side = document[view.side];
  const selection = pruneSelection(side, rawSelection);
  // The real member's every printable field (not only name and number); samples fill whatever the server has no value for.
  const holderValues = useHolderValues(design.id, person.kind === "holder" ? person.holder.id : null);
  const values = useMemo(() => previewValues(person, person.kind === "holder" ? holderValues.data?.values : null),
    [person, holderValues.data?.values]);
  const holderCutout = useHolderCutout(person.kind === "holder" ? person.holder : null);
  const photoState = useMemo(() => person.kind === "holder"
    ? holderPhotoState(holderCutout.data ?? null, person.holder.cutout) : SAMPLE_PHOTO, [person, holderCutout.data]);
  const documentColours = useMemo(() => collectColours(document), [document]);
  const proof = useCallback(() => exactPreview(design.id, document, view.side, { format: "png", longNames: false, dpi: 150 }),
    [design.id, document, view.side]);
  const issues = useMemo(() => designIssues(document, design.domain, assetColours), [document, design.domain, assetColours]);
  useCardFonts(design.id, useMemo(() => [document], [document]), values);
  const editing = useDesignerEditing({ update, sideName: view.side, side, stock: document.stock, selection, setSelection, canEdit,
    safeMm: document.guides?.safe_mm });
  const toggleSide = document.back_enabled && document.kind !== "certificate"
    ? () => changeView({ ...view, side: view.side === "front" ? "back" : "front" }) : undefined;
  useDesignerKeys(scope, { editing, selection, undo: working.undo, redo: working.redo, help: () => setShortcuts(true),
    zoom: (to) => setZoom((current) => stepZoom(current, to)), toggleSide });
  const rememberColour = (assetId: string, colour: string) => setAssetColours((current) => ({ ...current, [assetId]: colour }));
  const adopt = (fresh: CardDesign) => { working.adopt(fresh); setSelection([]); };
  const primary = selection.length === 1 ? side.layers.find((layer) => layer.id === selection[0]) ?? null : null;
  // With the format painter in "keep painting" mode, selecting one layer paints it.
  const select = (ids: string[]) => {
    setSelection(ids);
    const painter = editing.painter;
    if (painter?.sticky && canEdit && ids.length === 1 && ids[0] !== painter.from) editing.pasteStyle(ids);
  };
  const pick = (id: string, modifiers: PickModifiers) =>
    select(clickSelection(side.layers, modifiers.additive ? selection : [], id, modifiers));
  const setRulers = (rulers: Ruler[]) => update((current) => ({ ...current, guides: { ...guidesOf(current.guides), rulers } }));
  const showBoth = Boolean(view.both) && document.back_enabled && document.kind !== "certificate";
  const sideNames: SideName[] = showBoth ? ["front", "back"] : [view.side];
  const showIssue = (sideName: SideName, layerId: string | null) => {
    if (sideName !== view.side) setView({ ...view, side: sideName });
    setSelection(layerId ? [layerId] : []);
  };

  const advanced = mode === "advanced";
  const [templatesOpen, setTemplatesOpen] = useState(false);
  // Quick mode (always used on a phone) has no Checks panel, so the same list opens in a dialog (screens-06 F12).
  const [checksOpen, setChecksOpen] = useState(false);
  const flushForTools = async () => {
    if (!await working.flush()) throw new Error(t`Save your draft before continuing.`);
  };
  const templates = canEdit ? <StudioTemplates design={design} makerspaceId={makerspaceId} values={values} flush={flushForTools}
    revision={working.currentRevision} dirty={working.status !== "saved"} kind={document.kind} onAdopt={adopt}
    open={advanced ? templatesOpen : undefined} onClose={() => setTemplatesOpen(false)} /> : null;
  const flagged = issues.filter((issue) => issue.severity !== "info").length;
  const panelBox = "min-h-0 min-w-0 overflow-y-auto overscroll-contain rounded-card border border-line bg-panel p-3 [&_.grid>*]:min-w-0 [&_input]:min-w-0";

  return <BrandKitProvider designId={design.id}><ColourToolsProvider value={{ colours: documentColours, proof: design.id > 0 ? proof : undefined }}><GuideLockContext.Provider value={{ locked: guidesLocked, setLocked: setGuidesLocked }}><section ref={scope} className="grid min-w-0 grid-cols-1 gap-3" aria-label={title ?? t`Card designer`}>
    {working.deviceDraft ? <LiveStatus as="div" className="flex flex-wrap items-center gap-2 rounded-control border border-warn bg-warn-soft p-3 text-sm text-warn-ink">
      <span className="min-w-0 flex-1">{t`This device has changes that were not saved (${ph({ savedAt: new Date(working.deviceDraft.savedAt).toLocaleString(formatLocale()) })}).`}</span>
      <button type="button" className="desk-button min-h-11" onClick={working.restoreDeviceDraft}>{t`Restore them`}</button>
      <button type="button" className="desk-button-ghost min-h-11" onClick={working.discardDeviceDraft}>{t`Discard`}</button>
    </LiveStatus> : null}
    <p role="note" className="rounded-control border border-warn bg-warn-soft p-3 text-sm text-warn-ink lg:hidden">
      {phone ? t`On a phone you see a preview and can make quick changes (colours, text, paper). Open the studio on a larger screen to move and edit layers.`
        : t`The card studio works best on a larger screen. You can still use it here, one panel at a time.`}</p>
    <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-card border border-line bg-panel px-3 py-2">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="max-w-[16rem] truncate text-base font-bold text-ink" title={design.name}>{design.name || title}</h2>
        <DesignActions design={design} saveStatus={working.status} saveError={working.error} canEdit={canEdit}
          flush={working.flush} onRetry={() => void working.retry()} onReload={() => void working.reload()} />
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {phone ? null : <ModeSwitch mode={mode} onChange={changeMode} />}
        <DesignToolbar design={design} document={document} view={view} onAdopt={adopt} canEdit={canEdit} flush={flushForTools}
          person={person} onPerson={setPerson} zoom={zoom} onZoom={setZoom}
          checks={{ count: issueCount(issues), errors: issues.filter((issue) => issue.severity === "error").length }}
          onShowChecks={() => { if (advanced) setPanel("checks"); else setChecksOpen(true); }} onShortcuts={() => setShortcuts(true)}
          history={{ undo: working.undo, redo: working.redo, canUndo: working.canUndo, canRedo: working.canRedo }} />
      </div>
    </header>
    {person.kind === "holder" ? <>
      {holderValues.isLoading ? <LogoLoader label={t`Loading card holder…`} size={32} className="min-h-11 py-2" /> : null}
      <ErrorBlock error={holderValues.error} resource={t`card holder details`} onRetry={() => void holderValues.refetch()} />
      {holderCutout.isLoading ? <LogoLoader label={t`Loading the cut-out…`} size={32} className="min-h-11 py-2" /> : null}
      <ErrorBlock error={holderCutout.error} resource={t`the cut-out`} onRetry={() => void holderCutout.refetch()} />
    </> : null}
    <div className={`grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3 lg:h-[calc(100vh-10rem)] lg:min-h-[36rem] ${advanced ? "lg:grid-cols-[4rem_16.5rem_minmax(0,1fr)_20rem]" : "lg:grid-cols-[19rem_minmax(0,1fr)]"}`}>
      {advanced ? <StudioRail panel={panel} onPanel={setPanel} onTemplates={canEdit ? () => setTemplatesOpen(true) : undefined} flagged={flagged} /> : null}
      <div className={panelBox}>
        {advanced ? <DesignerSidePanel panel={panel} design={design} document={document} sideName={view.side}
          selection={selection} editing={editing} onPick={pick} onAssetColour={rememberColour} update={update}
          issues={issues} onIssue={showIssue} values={values}
          history={{ currentRevision: design.revision, prepare: async () => {
            if (working.status === "pending" || working.status === "saving") await working.flush();
            return working.currentRevision();
          }, onRestored: adopt, onReload: () => void working.reload() }} />
          : <QuickPanel document={document} sideName={view.side} domain={design.domain} designId={design.id} editing={editing}
            update={update} onAssetColour={rememberColour} answerFields={design.answer_fields} templates={templates} />}
      </div>
      <div className={`grid min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-2 lg:order-none ${phone ? "order-first" : ""}`}>
        <div className="grid gap-1 rounded-card border border-line bg-panel px-3 py-1">
          <CanvasBar document={document} view={view} onView={changeView} canEdit={canEdit} onDocument={(change) => update(change)} frontOnly={frontOnly} />
          {advanced ? <CanvasToolbar side={side} selection={selection} editing={editing} document={document} sideName={view.side}
            handTool={handTool} onHandTool={setHandTool} both={showBoth} onBoth={(both) => setView({ ...view, both })}
            onSide={(next) => changeView({ ...view, side: next })} frontOnly={frontOnly} /> : null}
        </div>
        <div className="min-h-0 overflow-auto rounded-card border border-line bg-surface p-4">
          <div className={`mx-auto grid min-h-full w-full content-center gap-2 ${showBoth ? "max-w-none" : "max-w-[46rem]"}`}>
            <div className={showBoth ? "grid gap-3 md:grid-cols-2" : "grid"}>
              {sideNames.map((name) => name === view.side ? <CardCanvas key={name} side={side} designId={design.id} values={values} mono={document.mono} stock={document.stock}
                watermark={document.watermark} guides={document.guides} sideName={view.side} onZoom={setZoom} handTool={handTool}
                photoState={photoState}
                showRulers={Boolean(view.showRulers) && advanced} onAddGuide={(axis, at_mm) => update((current) => addRulerLine(current, axis, at_mm))}
                onGuides={setRulers}
                selection={selection} gridMm={view.gridMm} showGrid={view.showGrid} zoom={zoom} readOnly={!canEdit || phone}
                onSelect={select} onPatch={editing.patch} onCheckpoint={working.checkpoint}
                label={view.side === "front" ? t`Front of the card, ${ph({ pageWidthMm: side.page_width_mm })} by ${ph({ pageHeightMm: side.page_height_mm })} mm` : t`Back of the card, ${ph({ pageWidthMm: side.page_width_mm })} by ${ph({ pageHeightMm: side.page_height_mm })} mm`} />
                : <div key={name} className="grid content-start gap-1">
                  <CardCanvas side={document[name]} designId={design.id} values={values} mono={document.mono} stock={document.stock}
                    watermark={document.watermark} sideName={name} photoState={photoState} selection={[]} gridMm={view.gridMm} showGrid={false}
                    zoom="fit" readOnly onSelect={() => undefined} onPatch={() => undefined} onCheckpoint={() => undefined}
                    label={name === "front" ? t`Front of the card, shown for reference` : t`Back of the card, shown for reference`} />
                  <button type="button" className="desk-button-ghost min-h-11 justify-self-center"
                    onClick={() => changeView({ ...view, side: name })}>{name === "front" ? t`Edit the front` : t`Edit the back`}</button>
                </div>)}
            </div>
            <p className="text-center text-xs text-muted">{t`The dashed line is the safe area: keep text inside it. Showing ${ph({ previewLabel: previewLabel(person) })}.`}</p>
          </div>
        </div>
      </div>
      {advanced ? <aside className={panelBox} aria-label={t`Layer settings`}>
        {primary ? <>
          <h3 className="mb-1 truncate text-sm font-bold text-ink">{layerName(primary)}</h3>
          <LayerInspector key={primary.id} side={side} layer={primary} designId={design.id} stock={document.stock} assetColours={assetColours}
            answerFields={design.answer_fields} onAssetColour={rememberColour}
            readOnly={!canEdit} onChange={(change) => editing.patchOne(primary.id, change)} />
        </> : selection.length > 1 ? <SelectionInspector side={side} selection={selection} editing={editing} />
          : <p className="text-sm text-muted">{t`Select a layer on the card or in the Layers list to change it. Shift-click to select several.`}</p>}
      </aside> : null}
    </div>
    <Modal open={checksOpen} title={t`Checks`} onClose={() => setChecksOpen(false)}>
      <PreflightPanel issues={issues} onPick={(sideName, layerId) => { setChecksOpen(false); showIssue(sideName, layerId); }} />
    </Modal>
    <ShortcutsDialog open={shortcuts} onClose={() => setShortcuts(false)} />
    {!advanced ? null : templates}
  </section></GuideLockContext.Provider></ColourToolsProvider></BrandKitProvider>;
}
