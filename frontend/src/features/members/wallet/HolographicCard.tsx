// The printed card with tilt, sheen and flip: the design drawn in the browser from its document
// (CardFaces); the server PNG is the fallback when that cannot load. Tilt and sheen run only
// with interface effects on and motion allowed; otherwise flip is an instant swap.
import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState, type PointerEvent } from "react";

import { useDelight, useReducedMotion } from "../../../components/delight/DelightProvider";
import { ErrorBlock } from "../../../components/ui";
import { useCardImage, type MyCard } from "./api";
import { CardFaceSvg, describeFace, faceAspect, useCardFace, useCardFaceFonts } from "./CardFaces";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type OrientationRequest = { requestPermission?: () => Promise<"granted" | "denied"> };

export function HolographicCard({ card }: { card: MyCard }) {
  const delight = useDelight();
  const reduced = useReducedMotion();
  const motion = delight.enabled && !reduced;
  const [flipped, setFlipped] = useState(false);
  const [tilt, setTilt] = useState({ x: 0, y: 0 });
  const [permission, setPermission] = useState<"idle" | "pending" | "granted" | "denied">("idle");
  const orientation = typeof window === "undefined" ? undefined : window.DeviceOrientationEvent as unknown as OrientationRequest | undefined;
  const needsPermission = motion && Boolean(orientation?.requestPermission) && permission !== "granted";
  const frame = useRef(0);
  const drawn = useCardFace(card, true);
  useCardFaceFonts(card, drawn.data);
  const fallback = drawn.isError;
  const front = useCardImage(card, "front", fallback);
  const back = useCardImage(card, "back", fallback && card.has_back);
  const name = flipped ? t`${ph({ cardTitle: card.title })} for ${ph({ cardName: card.name })}, back` : t`${ph({ cardTitle: card.title })} for ${ph({ cardName: card.name })}, front`;
  const Wrapper = card.has_back ? "button" : "div";
  const descriptionId = useId();
  const description = drawn.data ? describeFace(drawn.data, flipped && card.has_back ? "back" : "front") : "";

  const schedule = (next: { x: number; y: number }) => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => setTilt(next));
  };
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  useEffect(() => {
    if (!motion || !window.matchMedia?.("(pointer: coarse)").matches) return;
    if (needsPermission) return;
    const onOrientation = (event: DeviceOrientationEvent) => {
      const clampUnit = (value: number) => Math.max(-1, Math.min(1, value));
      schedule({ x: clampUnit((event.gamma ?? 0) / 30), y: clampUnit(((event.beta ?? 45) - 45) / 30) });
    };
    window.addEventListener("deviceorientation", onOrientation);
    return () => window.removeEventListener("deviceorientation", onOrientation);
  }, [motion, needsPermission]);

  function onPointerMove(event: PointerEvent<HTMLElement>) {
    if (!motion || event.pointerType === "touch") return;
    const box = event.currentTarget.getBoundingClientRect();
    schedule({ x: ((event.clientX - box.left) / box.width) * 2 - 1, y: ((event.clientY - box.top) / box.height) * 2 - 1 });
  }

  const transform = motion
    ? `perspective(1200px) rotateX(${-tilt.y * 9}deg) rotateY(${(flipped ? 180 : 0) + tilt.x * 9}deg)`
    : undefined;
  const face = "absolute inset-0 grid place-items-center overflow-hidden rounded-[4%] [backface-visibility:hidden]";
  const visibleImage = flipped ? back : front;
  const image = (url: string | undefined, label: string) => url
    ? <img src={url} alt="" className="h-full w-full object-contain" draggable={false} />
    : <span className="text-sm text-muted">{label}</span>;

  return <div className="grid justify-items-center gap-3">
    {description ? <p id={descriptionId} className="sr-only">{description}</p> : null}
    <Wrapper {...(card.has_back ? { type: "button" as const, onClick: () => setFlipped((value) => !value) } : { role: "img" })}
      aria-label={name} aria-describedby={description ? descriptionId : undefined} onPointerMove={onPointerMove} onPointerLeave={() => schedule({ x: 0, y: 0 })}
      style={{ aspectRatio: faceAspect(drawn.data) }}
      className={`relative w-full rounded-[4%] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
        drawn.data && drawn.data.document.front.page_height_mm > drawn.data.document.front.page_width_mm ? "max-w-[16rem]" : "max-w-md"}`}>
      <div className="relative h-full w-full [transform-style:preserve-3d]" style={{ transform,
        transition: motion ? "transform 650ms cubic-bezier(0.32,0.72,0,1)" : undefined }}>
        <div className={face} aria-hidden={flipped} style={motion ? undefined : { visibility: flipped ? "hidden" : "visible" }}>
          {drawn.data ? <CardFaceSvg face={drawn.data} side="front" />
            : image(front.data, front.isError ? t`The card image couldn't load.` : t`Loading the card…`)}
        </div>
        {card.has_back ? <div className={face} aria-hidden={!flipped}
          style={motion ? { transform: "rotateY(180deg)" } : { visibility: flipped ? "visible" : "hidden" }}>
          {drawn.data ? <CardFaceSvg face={drawn.data} side="back" />
            : image(back.data, back.isError ? t`The card image couldn't load.` : t`Loading the back…`)}
        </div> : null}
        {motion ? <span aria-hidden="true" className="pointer-events-none absolute inset-0 rounded-[4%] mix-blend-soft-light" style={{
          opacity: 0.18, background: `linear-gradient(${115 + tilt.x * 40}deg, rgba(232,255,113,0) 20%, #E8FF71 ${45 + tilt.y * 15}%, #B7E4F9 ${55 + tilt.y * 15}%, #FFF4E8 70%, rgba(255,244,232,0) 85%)` }} /> : null}
      </div>
    </Wrapper>
    {fallback && visibleImage.isError ? <ErrorBlock error={visibleImage.error} onRetry={() => void visibleImage.refetch()} /> : null}
    <div className="flex flex-wrap justify-center gap-2">
      {card.has_back ? <button type="button" className="desk-button min-h-11" aria-pressed={flipped}
        onClick={() => setFlipped((value) => !value)}>{flipped ? t`Show front` : t`Show back`}</button> : null}
      {needsPermission && window.matchMedia?.("(pointer: coarse)").matches ? <button type="button"
        className="desk-button-ghost min-h-11" disabled={permission === "pending"} onClick={async () => {
          setPermission("pending");
          const result = await orientation?.requestPermission?.().catch(() => "denied" as const);
          setPermission(result ?? "denied");
        }}>{t`Tilt with your phone`}</button> : null}
      {needsPermission && permission === "denied" ? <LiveStatus className="text-sm text-muted">{t`Motion access was not granted.`}</LiveStatus> : null}
    </div>
  </div>;
}
