// Lane L2's contribution to the studio registries (CARD-STUDIO-CANVA): the Elements and Colours rail panels, the "Shapes and
// frames" group of the Add panel, and the inspector sections for patterns and a band's gradient. Only lane L2 edits this file.
import { t } from "@lingui/core/macro";
import { Palette, Shapes } from "lucide-react";

import type { LaneContribution } from "./types";
import { ColourPanel } from "../ColourPanel";
import { ElementsPanel, ShapesAndFrames } from "../ElementsPanel";
import { PatternControls } from "../PatternControls";
import { GradientFill } from "../ShapeInspector";
import { BUILTIN_PANEL_ORDER } from "./types";
import type { Layer } from "../cardTypes";

const hasInside = (layer: Layer) => (layer.kind === "shape" && layer.shape !== "line" && layer.shape !== "bracket" && layer.shape !== "ring")
  || layer.kind === "band";

export const laneElements: LaneContribution = {
  panels: [
    { id: "elements", order: BUILTIN_PANEL_ORDER.add + 10, label: () => t`Elements`, icon: Shapes, Component: ElementsPanel },
    { id: "colours", order: BUILTIN_PANEL_ORDER.background + 10, label: () => t`Colours`, icon: Palette, Component: ColourPanel },
  ],
  addMenuGroups: [{ id: "shapes-and-frames", order: 100, title: () => t`Shapes and frames`, Component: ShapesAndFrames }],
  inspectorSections: [
    { id: "band-gradient", order: 250, title: () => t`Gradient`, applies: (layer) => layer.kind === "band", defaultOpen: false,
      Component: ({ layer, disabled, onChange }) => <GradientFill layer={layer} disabled={disabled} onChange={onChange} /> },
    { id: "pattern", order: 260, title: () => t`Pattern`, applies: hasInside, defaultOpen: false,
      Component: ({ layer, disabled, onChange }) => <PatternControls value={layer.pattern} disabled={disabled} width={layer.w_mm} height={layer.h_mm}
        onChange={(pattern) => onChange({ pattern })} /> },
  ],
};
