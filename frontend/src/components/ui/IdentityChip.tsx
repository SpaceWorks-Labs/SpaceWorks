import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Avatar } from "./Avatar";
import { DateChip } from "./DateChip";
import { Icon } from "./icon";
import { toneMarkClasses } from "./tones";
import type { Identity } from "./types";
export type IdentityChipProps = { identity: Identity; label?: string; draft?: boolean; decorative?: boolean };
export function IdentityChip({ identity, label, draft = false, decorative = false }: IdentityChipProps) {
  const [failedSrc, setFailedSrc] = useState<string>();
  if (identity.kind === "date") return <DateChip date={identity.date} timeZone={identity.timeZone} draft={draft} />;
  if (identity.kind === "avatar") return <Avatar decorative={decorative} name={identity.name} seed={identity.seed} size="lg" tone={draft ? "neutral" : undefined} />;
  if (identity.kind === "code") return <span role={decorative ? undefined : "img"} aria-hidden={decorative || undefined} aria-label={decorative ? undefined : label ?? identity.code}
    className={`inline-flex h-13 min-w-13 shrink-0 items-center justify-center rounded-md border px-2 font-sans text-sm font-semibold tabular-nums ${toneMarkClasses[draft ? "neutral" : "accent"]}`}>
    {identity.code}</span>;
  if (identity.kind === "image" && failedSrc !== identity.src) return <img src={identity.src} alt={decorative ? "" : label ?? t`Identity`}
    className="h-13 w-13 shrink-0 rounded-md border border-line object-cover" onError={() => setFailedSrc(identity.src)} />;
  return <span role={decorative ? undefined : "img"} aria-hidden={decorative || undefined} aria-label={decorative ? undefined : label ?? t`Identity`}
    className={`inline-flex h-13 w-13 shrink-0 items-center justify-center rounded-md border ${toneMarkClasses[!draft && identity.kind === "icon" ? identity.tone : "neutral"]}`}>
    <Icon name={identity.kind === "icon" ? identity.icon : "User"} /></span>;
}
