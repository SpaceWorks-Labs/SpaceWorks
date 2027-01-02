// Lane L4's contribution to the studio registries (CARD-STUDIO-CANVA): the Brand rail panel, the picture sections of the
// inspector (replace and crop, alt text) and the alt-text preflight check. Only lane L4 edits this file.
import { t } from "@lingui/core/macro";
import { Palette } from "lucide-react";

import { AltTextField } from "../AltTextField";
import { BrandPanel } from "../BrandPanel";
import { altTextCheck } from "../preflightAlt";
import { patternBudgetCheck } from "../preflightPattern";
import { ReplaceImage } from "../ReplaceImage";
import type { InspectorSectionProps, LaneContribution } from "./types";

const ALT_KINDS = new Set(["image", "logo", "photo", "icon"]);

const ReplaceSection = ({ layer, designId, disabled, onChange, onAssetColour }: InspectorSectionProps) =>
  <ReplaceImage layer={layer} designId={designId} disabled={disabled} onChange={onChange} onAssetColour={onAssetColour} />;
const AltSection = ({ layer, disabled, onChange }: InspectorSectionProps) =>
  <AltTextField value={layer.alt} disabled={disabled} onChange={(alt) => onChange({ alt })} />;

export const laneBrand: LaneContribution = {
  panels: [{ id: "brand", order: 450, label: () => t`Brand`, icon: Palette, Component: BrandPanel, visible: ({ noHistory, certificate }) => !noHistory || Boolean(certificate) }],
  inspectorSections: [
    { id: "image-replace", order: 250, title: () => t`Replace and crop`, applies: (layer) => layer.kind === "image", Component: ReplaceSection },
    { id: "alt-text", order: 260, title: () => t`Alt text`, applies: (layer) => ALT_KINDS.has(layer.kind), Component: AltSection },
  ],
  preflightChecks: [(document) => altTextCheck(document), (document) => patternBudgetCheck(document)],
};
