// The certificate designer: the card studio's engine mounted in certificate mode (decision 998): the same left rail (Add, Fields,
// Layers, Background, Brand, Page, Checks, History), canvas tools, inspector sections, colour tools, brand kit and keyboard as
// member and event cards, but ONE page (no back, no side switch, no duplex) on A4/Letter/A5 paper. Edits a v3 document held by
// the caller; saving, approval, publication and bulk issue stay with the surrounding screen. The built-in looks come from the server.
import { ph, t } from "@lingui/core/macro";
import { Redo2, Undo2 } from "lucide-react";
import { useCallback, useMemo, useRef, useState } from "react";

import { SegmentedControl } from "../../../components/ui/SegmentedControl";
import { ConfirmDialog } from "../../../components/ui/ConfirmDialog";
import type { CardDocument, StudioSubject } from "../../../components/card-designer/cardTypes";
import { BrandKitProvider } from "../../../components/card-designer/brandKit";
import { stepZoom, zoomPresets, type Zoom } from "../../../components/card-designer/canvasMath";
import { CanvasToolbar } from "../../../components/card-designer/CanvasToolbar";
import { CardCanvas } from "../../../components/card-designer/CardCanvas";
import { DesignerSidePanel, type Panel } from "../../../components/card-designer/DesignerSidePanel";
import { addRulerLine, layerName } from "../../../components/card-designer/designDocument";
import { collectColours } from "../../../components/card-designer/documentColours";
import { ColourToolsProvider } from "../../../components/card-designer/EyedropperButton";
import { GuideLockContext } from "../../../components/card-designer/guideLock";
import { guidesOf } from "../../../components/card-designer/GuidesOverlay";
import { LayerInspector } from "../../../components/card-designer/LayerInspector";
import { SelectInput } from "../../../components/card-designer/inspectorFields";
import type { PickModifiers } from "../../../components/card-designer/LayerList";
import { designIssues } from "../../../components/card-designer/designIssues";
import { issueCount } from "../../../components/card-designer/preflight";
import { clickSelection, pruneSelection } from "../../../components/card-designer/selection";
import { SelectionInspector } from "../../../components/card-designer/SelectionInspector";
import { CanvasBar, StudioRail } from "../../../components/card-designer/StudioChrome";
import { StudioAssetsProvider, type StudioAssets } from "../../../components/card-designer/studioAssets";
import { ShortcutsDialog } from "../../../components/card-designer/ShortcutsDialog";
import { useJoinedEdits, useUndoHistory, type RecordMode } from "../../../components/card-designer/undoHistory";
import type { Ruler } from "../../../components/card-designer/useGuideDrag";
import { useDesignerKeys } from "../../../components/card-designer/useDesignerKeys";
import { useCardFonts } from "../../../components/card-designer/useCardFonts";
import { useDesignerEditing } from "../../../components/card-designer/useDesignerEditing";
import type { ViewOptions } from "../../../components/card-designer/DesignToolbar";
import { CERTIFICATE_FIELDS } from "./certificateLayout";
import { CertificateExportMenu } from "./CertificateExportMenu";
import { fetchLook, useCertificateLooks } from "./certificateLooks";
import { CertificatePreviewAs } from "./CertificatePreviewAs";
import { CertificateRevisions } from "./CertificateRevisions";
import { useRecipientValues, type RevisionRef } from "./certificateStudioApi";
import type { PlannedRow } from "./issueApi";

/** What the studio needs from the event screen around it: ids for the recipient preview, the export and the history list. */
export type CertificateHost = { eventId: number; kind: string; artworkId: number | null; sampleName: string; revisions: RevisionRef[]; currentRevision: number | null };

const box = "min-h-0 min-w-0 overflow-y-auto overscroll-contain rounded-card border border-line bg-panel p-3 [&_.grid>*]:min-w-0 [&_input]:min-w-0";

export function CertificateStudio({ document, onChange, disabled = false, values, assets, makerspaceId, host }: {
  document: CardDocument; onChange: (document: CardDocument) => void; disabled?: boolean;
  values: Record<string, string>; assets: StudioAssets; makerspaceId?: number; host?: CertificateHost;
}) {
  const latest = useRef(document);
  latest.current = document;
  const apply = useCallback((next: CardDocument) => { latest.current = next; onChange(next); }, [onChange]);
  const steps = useUndoHistory(document, apply);
  const edits = useJoinedEdits();
  const history = { ...steps, record: (previous: CardDocument) => { edits.reset(); steps.record(previous); },
    undo: () => { edits.reset(); steps.undo(); }, redo: () => { edits.reset(); steps.redo(); } };
  const scope = useRef<HTMLElement>(null);
  const [shortcuts, setShortcuts] = useState(false);
  const [selection, setRaw] = useState<string[]>([]);
  const [panel, setPanel] = useState<Panel>("add");
  const [zoom, setZoom] = useState<Zoom>("fit");
  const [view, setView] = useState<ViewOptions>({ side: "front", showGrid: false, gridMm: 1, showRulers: true });
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [lookError, setLookError] = useState<string | null>(null);
  // F-16: replacing a design with a look is confirmed in the shared dialog, never `window.confirm`.
  const [pendingLook, setPendingLook] = useState<{ key: string; name: string } | null>(null);
  const [assetColours, setAssetColours] = useState<Record<string, string>>({});
  const [handTool, setHandTool] = useState(false);
  const [guidesLocked, setGuidesLocked] = useState(false);
  const [recipient, setRecipient] = useState<PlannedRow | null>(null);
  const looks = useCertificateLooks(makerspaceId);
  const recipientValues = useRecipientValues(host?.eventId ?? 0, host ? recipient : null);
  // The sample values, overlaid with what the chosen recipient's certificate would print (number and link stay samples).
  const shown = useMemo(() => ({ ...values, ...(recipient ? recipientValues.data?.values ?? {} : {}) }), [values, recipient, recipientValues.data]);
  const subject = useMemo<StudioSubject>(() => ({ id: 0, domain: "certificate", answer_fields: [], makerspace_id: makerspaceId, fields: CERTIFICATE_FIELDS() }), [makerspaceId]);
  const documentColours = useMemo(() => collectColours(document), [document]);
  const side = document.front;
  const chosen = pruneSelection(side, selection);
  const recordStep = steps.record;
  const update = useCallback((change: (current: CardDocument) => CardDocument, record: RecordMode = true) => {
    if (disabled) return;
    const previous = latest.current;
    const next = change(previous);
    if (next === previous) return;
    if (record !== "join") edits.reset();
    if (record && !(record === "join" && edits.joins(previous, next))) recordStep(previous);
    apply(next);
  }, [disabled, edits, recordStep, apply]);
  const editing = useDesignerEditing({ update, sideName: "front", side, stock: document.stock, selection: chosen, setSelection: setRaw,
    canEdit: !disabled, safeMm: document.guides?.safe_mm });
  // The same keyboard as the card studio: undo/redo, copy/paste, group, arrange, nudge, zoom (decision 344(c)).
  useDesignerKeys(scope, { editing, selection: chosen, undo: history.undo, redo: history.redo, help: () => setShortcuts(true),
    zoom: (to) => setZoom((current) => stepZoom(current, to)) });
  useCardFonts(0, useMemo(() => [document], [document]), shown, host?.eventId);
  const issues = useMemo(() => designIssues(document, "event_card", assetColours).filter((issue) => issue.id !== "no-name"), [document, assetColours]);
  const primary = chosen.length === 1 ? side.layers.find((layer) => layer.id === chosen[0]) ?? null : null;
  const pick = (id: string, modifiers: PickModifiers) => setRaw(clickSelection(side.layers, modifiers.additive ? chosen : [], id, modifiers));
  const select = (ids: string[]) => {
    setRaw(ids);
    const painter = editing.painter;
    if (painter?.sticky && !disabled && ids.length === 1 && ids[0] !== painter.from) editing.pasteStyle(ids);
  };
  const setRulers = (rulers: Ruler[]) => update((current) => ({ ...current, guides: { ...guidesOf(current.guides), rulers } }));
  const rememberColour = (id: string, colour: string) => setAssetColours((current) => ({ ...current, [id]: colour }));
  const flagged = issues.filter((issue) => issue.severity !== "info").length;

  function chooseLook(key: string) {
    if (!key || makerspaceId === undefined) return;
    const name = looks.data?.find((item) => item.key === key)?.label ?? key;
    if (side.layers.length) { setPendingLook({ key, name }); return; }
    void applyLook(key);
  }

  async function applyLook(key: string) {
    if (makerspaceId === undefined) return;
    try {
      const next = await fetchLook(makerspaceId, key, theme);
      update(() => next);
      setRaw([]);
      setLookError(null);
    } catch (error) { setLookError(error instanceof Error ? error.message : t`That look couldn't be loaded.`); }
  }

  const historyPanel = host ? <CertificateRevisions eventId={host.eventId} kind={host.kind} revisions={host.revisions} currentId={host.currentRevision}
    disabled={disabled} onUse={(next) => { update(() => next); setRaw([]); }} /> : undefined;

  return <StudioAssetsProvider value={assets}><BrandKitProvider designId={0} makerspaceId={makerspaceId}>
    <ColourToolsProvider value={{ colours: documentColours }}><GuideLockContext.Provider value={{ locked: guidesLocked, setLocked: setGuidesLocked }}>
    <section ref={scope} className="grid min-w-0 gap-3" aria-label={t`Certificate studio`}>
      <p role="note" className="rounded-control border border-warn bg-warn-soft p-3 text-sm text-warn-ink lg:hidden">
        {t`The certificate studio works best on a larger screen. You can still use it here, one panel at a time.`}</p>
      <header className="flex flex-wrap items-center gap-2 rounded-card border border-line bg-panel px-3 py-2">
        <button type="button" className="desk-button-ghost min-h-11 min-w-11" aria-label={t`Undo`} disabled={disabled || !history.canUndo} onClick={history.undo}>
          <Undo2 size={16} aria-hidden="true" /></button>
        <button type="button" className="desk-button-ghost min-h-11 min-w-11" aria-label={t`Redo`} disabled={disabled || !history.canRedo} onClick={history.redo}>
          <Redo2 size={16} aria-hidden="true" /></button>
        <SegmentedControl label={t`Zoom`} value={String(zoom)} onChange={(value) => setZoom(value === "fit" ? "fit" : Number(value))}
          options={zoomPresets().map((item) => ({ value: String(item.value), label: item.label }))} />
        {host ? <CertificatePreviewAs eventId={host.eventId} recipient={recipient} onRecipient={setRecipient} /> : null}
        {looks.data?.length ? <>
          <SegmentedControl label={t`Look colours`} value={theme} onChange={(value) => setTheme(value as "light" | "dark")}
            options={[{ value: "light", label: t`Light` }, { value: "dark", label: t`Dark` }]} />
          <SelectInput label={t`Start from a look`} value="" disabled={disabled}
            options={[{ value: "", label: t`Choose a look…` }, ...looks.data.map((item) => ({ value: item.key, label: item.label }))]}
            onChange={(key) => chooseLook(key)} />
        </> : null}
        {host ? <CertificateExportMenu eventId={host.eventId} document={document} artworkId={host.artworkId} kind={host.kind}
          sampleName={host.sampleName} recipient={recipient} onShortcuts={() => setShortcuts(true)} checks={issueCount(issues)}
          onChecks={() => setPanel("checks")} /> : <button type="button" className="desk-button-ghost min-h-11" onClick={() => setShortcuts(true)}>{t`Keyboard shortcuts`}</button>}
        <span className="ml-auto text-sm text-muted" role="status">{issueCount(issues) ? t`${ph({ issueCount: issueCount(issues) })} check(s) to look at` : t`All checks passed`}</span>
        {lookError ? <p role="alert" className="basis-full text-sm text-danger">{lookError}</p> : null}
        <ConfirmDialog open={pendingLook !== null} title={t`Replace this design?`} confirmLabel={t`Use this look`}
          message={pendingLook ? t`Replace this design with the ${ph({ pendingLookName: pendingLook.name })} look? You can undo it.` : ""}
          onCancel={() => setPendingLook(null)} onConfirm={() => { const key = pendingLook?.key; setPendingLook(null); if (key) void applyLook(key); }} />
        {recipient && recipientValues.isError ? <p role="alert" className="basis-full text-sm text-danger">{t`This recipient's values couldn't be loaded; the page shows the sample.`}</p> : null}
      </header>
      <div className="grid grid-cols-1 gap-3 lg:h-[calc(100vh-12rem)] lg:min-h-[36rem] lg:grid-cols-[4rem_16.5rem_minmax(0,1fr)_20rem]">
        <StudioRail panel={panel} onPanel={setPanel} onTemplates={() => setPanel("add")} noHistory certificate flagged={flagged} />
        <div className={box}>
          <DesignerSidePanel panel={panel} design={subject} document={document} sideName="front" selection={chosen}
            editing={editing} onPick={pick} onAssetColour={rememberColour} historyPanel={historyPanel}
            update={update} issues={issues} onIssue={(_side, id) => setRaw(id ? [id] : [])} values={shown} fieldOptions={CERTIFICATE_FIELDS()} />
        </div>
        <div className="grid min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-2">
          <div className="grid gap-1 rounded-card border border-line bg-panel px-3 py-1">
            <CanvasBar document={document} view={view} onView={setView} canEdit={!disabled} onDocument={(change) => update(change)} />
            <CanvasToolbar side={side} selection={chosen} editing={editing} document={document} sideName="front" handTool={handTool}
              onHandTool={setHandTool} frontOnly />
          </div>
          <div className="min-h-0 overflow-auto rounded-card border border-line bg-surface p-4">
            <div className="mx-auto grid min-h-full w-full max-w-[64rem] content-center">
              <CardCanvas side={side} designId={0} values={shown} mono={document.mono} stock={document.stock} watermark={document.watermark}
                selection={chosen} gridMm={view.gridMm} showGrid={view.showGrid} zoom={zoom} readOnly={disabled} guides={document.guides} sideName="front" onZoom={setZoom}
                handTool={handTool} showRulers={Boolean(view.showRulers)} onAddGuide={(axis, at_mm) => update((current) => addRulerLine(current, axis, at_mm))}
                onGuides={setRulers} onSelect={select} onPatch={editing.patch} onCheckpoint={() => history.record(latest.current)}
                label={t`Certificate page, ${ph({ pageWidthMm: side.page_width_mm })} by ${ph({ pageHeightMm: side.page_height_mm })} mm`} />
            </div>
          </div>
        </div>
        <aside className={box} aria-label={t`Layer settings`}>
          {primary ? <>
            <h3 className="mb-1 truncate text-sm font-bold text-ink">{layerName(primary)}</h3>
            <LayerInspector key={primary.id} side={side} layer={primary} designId={0} stock={document.stock} assetColours={assetColours} fieldOptions={CERTIFICATE_FIELDS()}
              onAssetColour={rememberColour} readOnly={disabled} onChange={(change) => editing.patchOne(primary.id, change)} />
          </> : chosen.length > 1 ? <SelectionInspector side={side} selection={chosen} editing={editing} />
            : <p className="text-sm text-muted">{t`Select a layer on the page or in the Layers list to change it. Shift-click to select several.`}</p>}
        </aside>
      </div>
      <ShortcutsDialog open={shortcuts} onClose={() => setShortcuts(false)} />
    </section>
    </GuideLockContext.Provider></ColourToolsProvider></BrandKitProvider></StudioAssetsProvider>;
}
