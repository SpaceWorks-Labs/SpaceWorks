// Lane L1's contribution to the studio registries (CARD-STUDIO-CANVA): the Fields panel in the left rail and the inspector's
// Mirror section. The canvas tools (flip, copy style, hand, sides) live in CanvasToolbar itself, which L1 owns.
import { t } from "@lingui/core/macro";
import { TextCursorInput } from "lucide-react";

import { FieldsPanel } from "../FieldsPanel";
import { MIRROR_KINDS, MirrorSection } from "../MirrorSection";
import type { LaneContribution } from "./types";

export const laneCanvas: LaneContribution = {
  panels: [{ id: "fields", order: 150, label: () => t`Fields`, icon: TextCursorInput, Component: FieldsPanel,
    visible: ({ noHistory, certificate }) => !noHistory || Boolean(certificate) }],
  inspectorSections: [{ id: "mirror", order: 850, title: () => t`Mirror`, applies: (layer) => MIRROR_KINDS.has(layer.kind), Component: MirrorSection }],
};
