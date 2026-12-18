// Barrel kept so existing imports keep resolving: the image and photo views live in layerViewsImage.tsx (lane L3) and the
// shape drawing in layerViewsShape.tsx (lane L2). Re-export only; add new views to the owning file.
export { ImageLayerView, PhotoLayerView, SampleCutout } from "./layerViewsImage";
export { ShapeSvg, usesSvgShape } from "./layerViewsShape";
