// Lane L3's contribution to the studio registries (CARD-STUDIO-CANVA). Only lane L3 edits this file.
// Text: "Text style" presets in the inspector and the Add panel. Images: the "Adjust" section for image and photo layers.
// Case, curve and hollow live in RichTextInspector (L3 owns it).
import { t } from "@lingui/core/macro";

import { ImageAdjustControls } from "../ImageAdjustControls";
import { TextStylesGroup, TextStyleSection } from "../TextStylePicker";
import type { LaneContribution } from "./types";

const isText = (layer: { kind: string }) => layer.kind === "text" || layer.kind === "data_field";

export const laneText: LaneContribution = {
  inspectorSections: [
    { id: "text-style", order: 50, title: () => t`Text style`, defaultOpen: false, applies: isText, Component: TextStyleSection },
    { id: "image-adjust", order: 250, title: () => t`Adjust`, defaultOpen: false,
      applies: (layer) => layer.kind === "image" || layer.kind === "photo",
      Component: ({ layer, disabled, onChange }) => <ImageAdjustControls layer={layer} disabled={disabled} onChange={onChange} /> },
  ],
  addMenuGroups: [{ id: "text-styles", order: 300, title: () => t`Text styles`, Component: TextStylesGroup }],
};
