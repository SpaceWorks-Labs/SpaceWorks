import { t } from "@lingui/core/macro";

export function linkKindLabel(kind: string): string {
  switch (kind) {
    case "repo": return t`Repository`;
    case "demo": return t`Demo`;
    case "video": return t`Video`;
    case "slides": return t`Slides`;
    case "cad": return t`CAD design`;
    case "pcb": return t`Circuit board design`;
    case "firmware": return t`Firmware`;
    case "other": return t`Other link`;
    default: return t`Unknown link type`;
  }
}

export function assetKindLabel(kind: string): string {
  switch (kind) {
    case "fab-2d": return t`2D fabrication file`;
    case "fab-3dprint": return t`3D printing file`;
    case "fab-cnc": return t`CNC file`;
    case "hardware-cad": return t`CAD design`;
    case "hardware-pcb": return t`Circuit board design`;
    case "firmware": return t`Firmware`;
    case "source": return t`Source code`;
    case "embroidery": return t`Embroidery file`;
    case "archives": return t`Archive`;
    case "video": return t`Video`;
    case "deck":
    case "slides": return t`Slides`;
    case "images": return t`Image`;
    case "model": return t`3D model`;
    case "resume": return t`Résumé`;
    default: return t`Unknown file type`;
  }
}
