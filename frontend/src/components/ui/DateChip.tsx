import { t } from "@lingui/core/macro";
import { formatDate } from "../../lib/format";
import { identityTone, toneMarkClasses } from "./tones";
import type { Tone } from "./types";
export type DateChipProps = { date: string; seed?: string; tone?: Tone; draft?: boolean; timeZone?: string };
export function DateChip({ date, seed = date, tone, draft, timeZone }: DateChipProps) {
  if (Number.isNaN(new Date(date).getTime())) return <span className="text-sm text-muted">{t`Unknown date`}</span>;
  return <time dateTime={date} aria-label={formatDate(date, { dateStyle: "long", timeZone })}
    className="inline-flex h-13 w-13 shrink-0 flex-col overflow-hidden rounded-md border border-line bg-panel text-center">
    <span className={`border px-1 text-xs font-semibold uppercase ${toneMarkClasses[draft ? "neutral" : tone ?? identityTone(seed)]}`}>
      {formatDate(date, { month: "short", timeZone })}</span>
    <span className="flex flex-1 items-center justify-center font-display text-xl font-semibold text-ink">{formatDate(date, { day: "numeric", timeZone })}</span>
  </time>;
}
