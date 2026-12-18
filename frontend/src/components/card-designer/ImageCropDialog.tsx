// The crop dialog (CARD-STUDIO-CANVA I2, B5). Two modes behind one contract (`cropTypes.ts`): `zoomFocal` hands back the
// layer's own zoom and focal point (non-destructive, the picture is never changed); `bake` hands back a new PNG of the framed
// region (a logo upload). Drag the picture, or use the sliders and arrow keys; every control has a keyboard path.
import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { formatNumber } from "../../lib/format";
import { Modal } from "../ui/Modal";
import { bakeBox, clampZoom, dragFocal, frameSize, KEY_STEP_PCT, placement, ZOOM_MAX, ZOOM_MIN, type Size } from "./cropMath";
import { CROP_ASPECTS, type CropAspect, type ImageCropDialogProps } from "./cropTypes";
import { clamp } from "./studioMath";

const label = (aspect: CropAspect, text: string) => (aspect === null ? t`Free` : text);

export function ImageCropDialog({ source, mode, aspect: initialAspect, initial, shape, onCirclePreviewChange, onApply, onCancel }: ImageCropDialogProps) {
  const [url, setUrl] = useState<string | null>(typeof source === "string" ? source : null);
  const [natural, setNatural] = useState<Size | null>(null);
  const [aspect, setAspect] = useState<CropAspect>(initialAspect);
  const [zoom, setZoom] = useState(() => clampZoom(initial?.zoom ?? 1));
  const [focal, setFocal] = useState(() => ({ x: initial?.focal_x_pct ?? 50, y: initial?.focal_y_pct ?? 50 }));
  const [failure, setFailure] = useState<string | null>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const [baking, setBaking] = useState(false);
  const bakeInFlight = useRef(false);
  const drag = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (typeof source === "string") { setUrl(source); return undefined; }
    const made = URL.createObjectURL(source);
    setUrl(made);
    return () => URL.revokeObjectURL(made);
  }, [source]);

  const frame = frameSize(aspect, natural ?? { w: 1, h: 1 });
  const box = natural ? placement(frame, natural, zoom, focal.x, focal.y) : { x: 0, y: 0, w: frame.w, h: frame.h };

  function move(dx: number, dy: number) {
    if (!natural) return;
    const next = dragFocal(frame, natural, zoom, focal.x, focal.y, dx, dy);
    setFocal({ x: next.fx, y: next.fy });
  }
  const down = (event: PointerEvent) => { drag.current = { x: event.clientX, y: event.clientY }; (event.currentTarget as Element).setPointerCapture?.(event.pointerId); };
  const dragMove = (event: PointerEvent) => {
    if (!drag.current) return;
    move(event.clientX - drag.current.x, event.clientY - drag.current.y);
    drag.current = { x: event.clientX, y: event.clientY };
  };
  const up = () => { drag.current = null; };
  function keys(event: KeyboardEvent) {
    const arrows: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const step = arrows[event.key];
    if (step) {  // an arrow moves the picture's window in that direction, so the focal point moves with it
      event.preventDefault();
      setFocal({ x: clamp(focal.x + step[0] * KEY_STEP_PCT, 0, 100), y: clamp(focal.y + step[1] * KEY_STEP_PCT, 0, 100) });
    } else if (event.key === "+" || event.key === "=") { event.preventDefault(); setZoom(clampZoom(zoom + 0.1)); }
    else if (event.key === "-") { event.preventDefault(); setZoom(clampZoom(zoom - 0.1)); }
    else if (event.key === "Enter") { event.preventDefault(); void apply(); }
  }

  async function apply() {
    if (!natural || bakeInFlight.current) return;
    setFailure(null);
    if (mode === "zoomFocal") {
      onApply({ zoom: clampZoom(zoom), focal_x_pct: Math.round(focal.x), focal_y_pct: Math.round(focal.y) });
      return;
    }
    bakeInFlight.current = true;
    setBaking(true);
    try {
      const target = bakeBox(frame, natural, zoom, focal.x, focal.y);
      const canvas = document.createElement("canvas");
      canvas.width = target.out.w; canvas.height = target.out.h;
      const context = canvas.getContext("2d");
      if (!context || !imageRef.current) throw new Error();
      context.drawImage(imageRef.current, target.x, target.y, target.w, target.h);
      const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
      if (!blob) throw new Error();
      onApply({ blob });
    } catch {
      setFailure(t`This picture could not be cropped. Try another file.`);
    } finally {
      bakeInFlight.current = false;
      setBaking(false);
    }
  }

  return <Modal open onClose={onCancel} busy={baking} title={t`Crop picture`}
    footer={<div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button type="button" className="desk-button w-full sm:w-auto" disabled={baking} onClick={onCancel}>{t`Cancel`}</button>
      <button type="button" className="desk-button-primary w-full sm:w-auto" disabled={!natural || baking} onClick={() => void apply()}>{t`Apply crop`}</button>
    </div>}>
    <div className="grid gap-3">
      {mode === "zoomFocal" ? <p className="text-xs text-muted">{t`Layer frame`}</p> : <div role="group" aria-label={t`Frame shape`} className="flex flex-wrap gap-1">
        {CROP_ASPECTS.map((item) => <button key={item.label} type="button" aria-pressed={item.aspect === aspect}
          className={`min-h-11 rounded-control border px-3 text-sm focus-visible:outline-2 focus-visible:outline-focus ${item.aspect === aspect ? "border-accent-ink bg-accent-soft" : "border-line"}`}
          onClick={() => setAspect(item.aspect)}>{label(item.aspect, item.label)}</button>)}
      </div>}
      <div className="grid place-items-center">
        <div role="application" tabIndex={0} data-testid="crop-frame"
          aria-label={t`Crop frame. Arrow keys move the picture, plus and minus zoom, Enter applies.`}
          className={`relative touch-none overflow-hidden border-2 border-accent-ink bg-surface focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${shape === "circle" ? "rounded-full" : "rounded-control"}`}
          style={{ width: frame.w, height: frame.h, cursor: natural ? "grab" : "progress" }}
          onPointerDown={down} onPointerMove={dragMove} onPointerUp={up} onPointerCancel={up} onKeyDown={keys}>
          {url ? <img ref={imageRef} src={url} alt="" draggable={false} className="pointer-events-none absolute max-w-none select-none"
            style={{ left: box.x, top: box.y, width: box.w, height: box.h }}
            onLoad={(event) => setNatural({ w: event.currentTarget.naturalWidth, h: event.currentTarget.naturalHeight })}
            onError={() => setFailure(t`This picture could not be opened.`)} /> : null}
        </div>
      </div>
      <label className="grid gap-1 text-xs font-semibold text-muted">
        <span>{t`Zoom`}: {formatNumber(zoom, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}×</span>
        <input type="range" min={ZOOM_MIN} max={ZOOM_MAX} step={0.1} value={zoom} onChange={(event) => setZoom(clampZoom(Number(event.target.value)))} />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Left–right`}</span>
          <input type="range" min={0} max={100} step={1} value={Math.round(focal.x)} onChange={(event) => setFocal({ ...focal, x: Number(event.target.value) })} /></label>
        <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Up–down`}</span>
          <input type="range" min={0} max={100} step={1} value={Math.round(focal.y)} onChange={(event) => setFocal({ ...focal, y: Number(event.target.value) })} /></label>
      </div>
      {onCirclePreviewChange ? <label className="flex min-h-11 items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={shape === "circle"} onChange={(event) => onCirclePreviewChange(event.target.checked)} />
        {t`Preview as a circle`}
      </label> : null}
      {shape === "circle" ? <p className="text-xs text-muted">{t`The circle only previews the shape. The saved picture stays square.`}</p> : null}
      {failure ? <p role="alert" className="text-xs text-danger">{failure}</p> : null}
    </div>
  </Modal>;
}
