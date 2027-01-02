import { useSyncExternalStore } from "react";
import { currentTheme, subscribeTheme } from "../../lib/theme";
import { t } from "@lingui/core/macro";
import { LogoLoader } from "../LogoLoader";
import { useDelight, type DelightArtwork } from "./DelightProvider";
import "./delight.css";

/** Artwork remains owned by ARTWORK. Never generate substitute programme illustrations. */
export function DelightArt({ name, className = "" }: { name: keyof DelightArtwork; className?: string }) {
  const { enabled, artwork } = useDelight();
  const source = artwork[name];
  const theme = useSyncExternalStore(subscribeTheme, currentTheme, () => "light" as const);
  if (!enabled || !source) return null;
  return <span aria-hidden="true" className={`pointer-events-none inline-block ${className}`}>
    <img alt="" src={source[theme]} width={source.width} height={source.height} className="h-full w-full object-contain" draggable={false} />
  </span>;
}

/** One loader implementation: the Space Works box-opening animation (see `LogoLoader`). */
export function BrandLoader({ label = t`Loading` }: { label?: string }) {
  return <LogoLoader label={label} size={48} className="min-h-16 py-3" />;
}

export function MoodGlyph({ mood }: { mood: "welcome" | "success" | "waiting" | "empty" | "error" }) {
  return <DelightArt name={mood} className="sw-delight-glyph h-12 w-12" />;
}
