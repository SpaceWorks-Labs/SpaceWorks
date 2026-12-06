// The inspector registry: sections and preflight checks contributed by the Canva lanes, in order. LayerInspector renders them
// among its built-in sections; DesignerSidePanel adds the preflight checks to the Checks panel.
import { byOrder, type InspectorSectionSpec, type PreflightCheck } from "./types";
import { laneBrand } from "./laneBrand";
import { laneCanvas } from "./laneCanvas";
import { laneElements } from "./laneElements";
import { laneText } from "./laneText";

const lanes = [laneCanvas, laneElements, laneText, laneBrand];

export const inspectorSections = (): InspectorSectionSpec[] => byOrder(lanes.flatMap((lane) => lane.inspectorSections ?? []));
export const preflightChecks = (): PreflightCheck[] => lanes.flatMap((lane) => lane.preflightChecks ?? []);
