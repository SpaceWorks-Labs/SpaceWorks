import { useState } from "react";
import { t } from "@lingui/core/macro";
import { identityTone, toneMarkClasses } from "./tones";
import type { Tone } from "./types";
export type AvatarProps = { name: string; seed?: string; tone?: Tone; size?: "sm" | "md" | "lg"; /** A picture to show instead of the initials (the person's own profile photo). */ src?: string | null; decorative?: boolean };
export function Avatar({ name, seed = name, tone, size = "md", src, decorative = false }: AvatarProps) {
  const [failedSrc, setFailedSrc] = useState<string>();
  const label = decorative ? undefined : name || t`Unknown person`;
  const initials = name.trim().split(/\s+/u).filter(Boolean).slice(0, 2).map(part => Array.from(part)[0]).join("").toLocaleUpperCase() || "?";
  const sizes = { sm: "h-8 w-8 text-xs", md: "h-11 w-11 text-sm", lg: "h-13 w-13 text-base" };
  if (src && src !== failedSrc) return <img src={src} alt={label ?? ""} onError={() => setFailedSrc(src)} className={`inline-flex shrink-0 rounded-full border border-line object-cover ${sizes[size]}`} />;
  return <span role={decorative ? undefined : "img"} aria-hidden={decorative || undefined} aria-label={label}
    className={`inline-flex shrink-0 items-center justify-center rounded-full border font-semibold ${sizes[size]} ${toneMarkClasses[tone ?? identityTone(seed)]}`}>{initials}</span>;
}
