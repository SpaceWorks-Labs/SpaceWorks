// The add-menu registry: element groups contributed by the Canva lanes, in order, appended to the Add panel by AddLayerMenu.
import { byOrder, type AddMenuGroupSpec } from "./types";
import { laneBrand } from "./laneBrand";
import { laneCanvas } from "./laneCanvas";
import { laneElements } from "./laneElements";
import { laneText } from "./laneText";

const lanes = [laneCanvas, laneElements, laneText, laneBrand];

export const addMenuGroups = (): AddMenuGroupSpec[] => byOrder(lanes.flatMap((lane) => lane.addMenuGroups ?? []));
