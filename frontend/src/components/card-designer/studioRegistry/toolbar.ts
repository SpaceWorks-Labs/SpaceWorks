// The toolbar registry: button groups contributed by the Canva lanes, in order, for lane L1's CanvasToolbar to render.
import { byOrder, type ToolbarGroupSpec } from "./types";
import { laneBrand } from "./laneBrand";
import { laneCanvas } from "./laneCanvas";
import { laneElements } from "./laneElements";
import { laneText } from "./laneText";

const lanes = [laneCanvas, laneElements, laneText, laneBrand];

export const toolbarGroups = (): ToolbarGroupSpec[] => byOrder(lanes.flatMap((lane) => lane.toolbarGroups ?? []));
