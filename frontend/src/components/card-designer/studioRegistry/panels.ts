// The panel registry: left-rail panels contributed by the Canva lanes, in order. StudioRail shows them among the built-in
// panels and DesignerSidePanel renders the active one.
import { byOrder, type PanelSpec } from "./types";
import { laneBrand } from "./laneBrand";
import { laneCanvas } from "./laneCanvas";
import { laneElements } from "./laneElements";
import { laneText } from "./laneText";

const lanes = [laneCanvas, laneElements, laneText, laneBrand];

export const panels = (): PanelSpec[] => byOrder(lanes.flatMap((lane) => lane.panels ?? []));
