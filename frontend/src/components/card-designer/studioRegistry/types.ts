// Contracts of the studio registries (CARD-STUDIO-CANVA interface note 1). The built-in studio renders its own sections, rail
// panels, add-menu groups and toolbar groups; each Canva lane contributes more through ONE lane file of its own
// (`laneCanvas`, `laneElements`, `laneText`, `laneBrand`) and never edits the shared components. Every list is sorted by
// `order` (built-ins sit at the BUILTIN_* anchors below), and an unknown id is harmless: nothing validates ids, so a lane can
// add an entry without asking for a new slot.
import type { LucideIcon } from "lucide-react";
import type { ComponentType } from "react";

import type { CardDocument, Layer, Side, SideName, StudioSubject } from "../cardTypes";
import type { Issue } from "../preflight";
import type { DesignerEditing } from "../useDesignerEditing";

/** Everything an inspector section may need about the selected layer. */
export type InspectorSectionProps = {
  layer: Layer; side: Side; designId: number; stock: string; assetColours: Record<string, string>;
  /** True when the design is read-only or the layer is locked. */ disabled: boolean;
  /** True when the design is read-only (a locked layer can still be unlocked). */ readOnly: boolean;
  onChange: (patch: Partial<Layer>) => void;
  /** Reports a replaced picture's mean colour to the contrast checker. */ onAssetColour?: (assetId: string, colour: string) => void;
  answerFields?: { key: string; label: string }[]; fieldOptions?: { key: string; label: string }[];
};
/** A collapsible inspector section (wrapped in `InspectorSection`). Rendered only when `applies(layer)`. */
export type InspectorSectionSpec = {
  id: string; order: number; title: () => string; defaultOpen?: boolean;
  applies: (layer: Layer) => boolean; Component: ComponentType<InspectorSectionProps>;
};

/** What a rail panel receives (the same facts `DesignerSidePanel` has). */
export type PanelProps = {
  design: StudioSubject; document: CardDocument; sideName: SideName; selection: string[]; editing: DesignerEditing;
  update: (change: (current: CardDocument) => CardDocument) => void; values: Record<string, string>; readOnly: boolean;
  onAssetColour: (assetId: string, colour: string) => void;
};
/** A panel of the left rail. `id` becomes the rail key, so it must not collide with a built-in key (add, layers, background,
 *  library, templates, guides, checks, history). */
export type PanelSpec = {
  id: string; order: number; label: () => string; icon: LucideIcon; Component: ComponentType<PanelProps>;
  /** Hide on a certificate draft (no history, no space library there); `certificate` is true in certificate mode, where Brand and Fields show. */
  visible?: (context: { noHistory: boolean; certificate?: boolean }) => boolean;
};

export type AddMenuProps = {
  side: Side; stock: string; domain: StudioSubject["domain"]; designId: number; readOnly: boolean; full: boolean;
  onAdd: (layer: Layer) => void; onAssetColour: (assetId: string, colour: string) => void;
  update?: (change: (current: CardDocument) => CardDocument) => void;
};
/** A titled group appended to the Add panel below the built-in tiles. */
export type AddMenuGroupSpec = { id: string; order: number; title: () => string; Component: ComponentType<AddMenuProps> };

export type ToolbarProps = {
  side: Side; selection: string[]; editing: DesignerEditing; document?: CardDocument; sideName?: SideName;
};
/** A group of buttons for the bar above the canvas (rendered by lane L1's `CanvasToolbar`). */
export type ToolbarGroupSpec = { id: string; order: number; Component: ComponentType<ToolbarProps> };

/** A preflight check a lane adds (non-blocking checks use severity "warn"); results join the Checks panel. */
export type PreflightCheck = (document: CardDocument, context: { assetColours: Record<string, string> }) => Issue[];

/** What one lane contributes. Every list is optional; a lane file exports exactly one of these. */
export type LaneContribution = {
  inspectorSections?: InspectorSectionSpec[]; panels?: PanelSpec[]; addMenuGroups?: AddMenuGroupSpec[];
  toolbarGroups?: ToolbarGroupSpec[]; preflightChecks?: PreflightCheck[];
};

/** Orders of the built-in entries, so a lane can slot an entry before or after them. */
export const BUILTIN_SECTION_ORDER = { position: 100, kind: 200, arrange: 900 } as const;
export const BUILTIN_PANEL_ORDER = { add: 100, layers: 200, background: 300, library: 400, templates: 500, guides: 600,
  checks: 700, history: 800 } as const;

export const byOrder = <T extends { order: number; id: string }>(items: T[]): T[] =>
  [...items].sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
