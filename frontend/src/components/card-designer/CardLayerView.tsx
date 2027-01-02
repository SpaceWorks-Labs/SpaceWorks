import { isQrKind } from "./qrKinds";
import { t } from "@lingui/core/macro";
import { useEffect, useState, type CSSProperties } from "react";

import { staffRequestBlob } from "../../lib/api";
import type { Background, Layer } from "./cardTypes";
import { PT_TO_MM } from "./cardGeometry";
import { merge } from "./dataFields";
import { cssNumber, gradientCss, rgbCss } from "./studioMath";
import { assetUrlPath } from "./designerApi";
import { useStudioAssets, type StudioAssets } from "./studioAssets";
import { CertificateIdView, SealLayerView, SignatureLayerView } from "./layerViewsCertificate";
import { ImageLayerView, PhotoLayerView, ShapeSvg, usesSvgShape } from "./layerViewsMedia";
import type { PhotoState } from "./photoVariant";
import { IconLayerView } from "./IconLayerView";
import { BarcodeView, useFittedText } from "./layerExtras";
import { RichTextLayer } from "./RichTextLayer";
import { isRichText } from "./studioText";
import { isCurvable } from "./curvePlan";
import { applyCase, effectiveCase } from "./textCase";
import { curvedText, TextCurve } from "./TextCurve";
import { cardTextBaselines, lineBoxBaseline } from "./textFit";

const assetCache = new Map<string, Promise<string>>();
const studioCaches = new WeakMap<StudioAssets, Map<string, Promise<string>>>();
const EMPTY_ASSET = { url: null, failed: false };

function cacheFor(assets: StudioAssets | null) {
  if (!assets) return assetCache;
  let cache = studioCaches.get(assets);
  if (!cache) {
    cache = new Map();
    studioCaches.set(assets, cache);
  }
  return cache;
}

/** The picture's address, or `failed` once loading it did not work. */
export function useAssetResult(designId: number, assetId: string | undefined | null) {
  const assets = useStudioAssets();
  const key = assetId ? `${designId}:${assetId}` : null;
  const [result, setResult] = useState<{ key: string; assets: StudioAssets | null; url: string | null; failed: boolean } | null>(null);
  useEffect(() => {
    if (!assetId || !key) return;
    const cache = cacheFor(assets);
    let request = cache.get(key);
    if (!request) {
      request = assets ? assets.load(assetId)
        : staffRequestBlob(assetUrlPath(designId, assetId)).then((blob) => URL.createObjectURL(blob));
      cache.set(key, request);
    }
    let live = true;
    request.then((url) => { if (live) setResult({ key, assets, url, failed: false }); }).catch(() => {
      if (cache.get(key) === request) cache.delete(key);
      if (live) setResult({ key, assets, url: null, failed: true });
    });
    return () => { live = false; };
  }, [designId, assetId, key, assets]);
  return result && result.key === key && result.assets === assets ? result : EMPTY_ASSET;
}

export function useAssetUrl(designId: number, assetId: string | undefined | null) {
  return useAssetResult(designId, assetId).url;
}

export function backgroundStyle(background: Background, imageUrl: string | null): CSSProperties {
  if (background.kind === "colour") return { background: rgbCss(background.colour) };
  if (background.kind === "gradient") {
    return { background: gradientCss(background, 85.6, 54) };
  }
  const dim = cssNumber(background.dim_pct, 0, 0, 100) / 100;
  return { backgroundColor: rgbCss(background.fallback ?? "#FFFFFF"),
    backgroundImage: imageUrl ? `linear-gradient(rgba(0,0,0,${dim}), rgba(0,0,0,${dim})), url(${imageUrl})` : undefined,
    backgroundSize: background.fit === "stretch" ? "100% 100%" : background.fit, backgroundPosition: "center", backgroundRepeat: "no-repeat" };
}

function QrPlaceholder() {
  const grid = 25, quiet = 4, last = grid - quiet - 1, active = grid - 2 * quiet;
  return <div className="h-full w-full bg-white" aria-hidden="true">
    <svg viewBox={`0 0 ${grid} ${grid}`} preserveAspectRatio="xMidYMid meet" className="h-full w-full" shapeRendering="crispEdges">
      {Array.from({ length: active * active }, (_v, i) => [quiet + i % active, quiet + Math.floor(i / active)] as const)
        .filter(([x, y]) => (x * 7 + y * 3) % 5 < 2 || ((x === quiet || x === last || y === quiet || y === last) && (x < 10 || y < 10)))
        .map(([x, y]) => <rect key={`${x}-${y}`} x={x} y={grid - 1 - y} width="1" height="1" fill="#142C2A" />)}
    </svg>
  </div>;
}

/** Real images for a holder's own card (the printed-card view); the designer passes none and shows placeholders. */
/** `photo_cutout` is the holder's cut-out as a data URI; `use_cutout` says whether they chose it (otherwise the original shows). */
export type LiveImages = { photo: string | null; photo_cutout?: string | null; use_cutout?: boolean; logos: Record<string, string | null>; assets: Record<string, string | null>;
  desk_qr: string | null; verify_qr: string | null; checkin_qr?: string | null; barcodes?: Record<string, string | null> };

function TextLayerView({ layer, px, values, mono }: { layer: Layer; px: number; values: Record<string, string>; mono: boolean }) {
  // Case is applied to the merged text here (twin of the server), so the fit measures the cased text; `uppercase` is not passed on.
  const text = applyCase(merge(layer.text ?? "", values), effectiveCase(layer));
  const fitted = useFittedText({ ...layer, uppercase: false }, text, px);
  const width = layer.w_mm * px, height = layer.h_mm * px;
  const fontSize = Number(fitted.style.fontSize);
  const { first, leading } = cardTextBaselines(fontSize, layer.line_height ?? 1.2,
    fitted.lines.length, height, layer.valign);
  const { whiteSpace, ...fontStyle } = fitted.style;
  const lineTop = first - lineBoxBaseline(fontSize, fontStyle.fontFamily, fontStyle.fontWeight);
  return <div className="relative overflow-hidden" style={{ ...fontStyle, width, height, lineHeight: 1,
    color: mono ? "#000000" : rgbCss(layer.colour), letterSpacing: (layer.tracking_pt ?? 0) * PT_TO_MM * px,
    textAlign: layer.align ?? "left" }}>
    {fitted.lines.map((line, index) => <div key={index} dir="auto" className="absolute inset-x-0"
      style={{ top: lineTop + index * leading, whiteSpace }}>{line}</div>)}
  </div>;
}

/** One layer drawn to scale: `px` converts millimetres to CSS pixels. Static; the canvas adds interaction. */
export function CardLayerView({ layer, px, values, designId, mono, live, photoState }: { layer: Layer; px: number;
  values: Record<string, string>; designId: number; mono: boolean; live?: LiveImages;
  /** The designer's "Preview as" person; a holder's own card (`live`) derives it from the live images. */ photoState?: PhotoState }) {
  const fetched = useAssetResult(designId, !live && layer.kind === "image" ? layer.asset_id : null);
  const imageUrl = live ? (layer.asset_id ? live.assets[layer.asset_id] ?? null : null) : fetched.url;
  const grey = mono ? "grayscale(1)" : undefined;
  if (layer.kind === "text" || layer.kind === "data_field") {
    // Curved text is one line on an arc; text outside the Latin range (a merged name, say) stays straight, as on the server.
    if (layer.curve_deg && isCurvable(curvedText(layer, values, values.locale))) {
      return <TextCurve layer={layer} px={px} values={values} mono={mono} locale={values.locale} />;
    }
    return isRichText(layer) ? <RichTextLayer layer={layer} px={px} values={values} mono={mono} locale={values.locale} />
      : <TextLayerView layer={layer} px={px} values={values} mono={mono} />;
  }
  if (layer.kind === "signature" || layer.kind === "signature_row") return <SignatureLayerView layer={layer} px={px} values={values} mono={mono} />;
  if (layer.kind === "seal") return <SealLayerView layer={layer} px={px} values={values} mono={mono} />;
  if (layer.kind === "certificate_id") return <CertificateIdView layer={layer} px={px} values={values} mono={mono} />;
  if (layer.kind === "barcode") {
    const source = layer.source ?? "number";
    const image = live ? live.barcodes?.[layer.symbology && layer.symbology !== "code128" ? `${source}:${layer.symbology}` : source] ?? null : null;
    return <BarcodeView layer={layer} values={values} image={image} designId={live ? 0 : designId} />;
  }
  if (layer.kind === "photo") {
    const state = live ? { cutout: live.photo_cutout ?? null, useCutout: Boolean(live.use_cutout), sample: false } : photoState;
    return <PhotoLayerView layer={layer} px={px} values={values} mono={mono} photo={live?.photo ?? null} state={state} />;
  }
  if (layer.kind === "shape" || layer.kind === "band") {
    if (usesSvgShape(layer)) return <ShapeSvg layer={layer} px={px} mono={mono} />;
    const stroke = typeof layer.stroke === "string" ? rgbCss(layer.stroke) : null;
    if (layer.shape === "line") return <div className="h-full w-full" style={{ borderTop: `${Math.max(1, (layer.stroke_mm ?? 0.3) * px)}px solid ${stroke ?? rgbCss(layer.fill)}`, marginTop: "50%" }} />;
    return <div className="h-full w-full" style={{ background: layer.fill ? rgbCss(layer.fill) : "transparent",
      border: stroke ? `${Math.max(1, (layer.stroke_mm ?? 0.3) * px)}px solid ${stroke}` : undefined,
      borderRadius: layer.shape === "ellipse" ? "50%" : (layer.radius_mm ?? 0) * px }} />;
  }
  if (layer.kind === "icon") return <IconLayerView layer={layer} mono={mono} />;
  if (layer.kind === "perforation") {
    const vertical = layer.orientation !== "horizontal";
    return <div className="h-full w-full" style={{ [vertical ? "borderLeft" : "borderTop"]: `1px dashed ${layer.colour}`,
      marginLeft: vertical ? "50%" : undefined, marginTop: vertical ? undefined : "50%" }} />;
  }
  if (isQrKind(layer.kind)) {
    const qr = live?.[layer.kind as "desk_qr" | "verify_qr" | "checkin_qr"];
    if (!live) return <QrPlaceholder />;
    return qr ? <div className="h-full w-full bg-white"><img src={qr} alt="" className="h-full w-full object-contain" /></div> : null;
  }
  if (layer.kind === "logo" && live) {
    const logo = live.logos[layer.source ?? "space"];
    return logo ? <div className="h-full w-full" style={{ background: layer.tile ? "#FFFFFF" : undefined }}>
      <img src={logo} alt="" className="h-full w-full object-contain" style={{ filter: grey }} /></div> : null;
  }
  if (layer.kind === "image") return <ImageLayerView layer={layer} px={px} url={imageUrl} mono={mono} failed={fetched.failed} />;
  return <div className="grid h-full w-full place-items-center rounded-control border border-dashed border-line text-[10px] text-muted"
    style={{ background: layer.tile ? "#FFFFFF" : undefined }}>{layer.source === "symbol" ? t`Symbol` : layer.source === "organisation" ? t`Organisation logo` : layer.source === "event" ? t`Event logo` : t`Space logo`}</div>;
}
