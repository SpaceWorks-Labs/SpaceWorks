import { formatLocale } from "../../lib/format";
import { safePublicLink } from "../publicPages/PublicCollectionCards";
import { t } from "@lingui/core/macro";
import {
  AtSign, Bot, BrainCircuit, Code, Cpu, FolderGit2, Globe, Hash, HeartHandshake, Link2, Palette, Printer,
  Sparkles, Wrench, type LucideIcon,
} from "lucide-react";

/** A known IANA zone, or undefined (the viewer's zone) when the row has none or the name is invalid. */
export function knownZone(timeZone?: string | null): string | undefined {
  if (!timeZone) return undefined;
  try { new Intl.DateTimeFormat("en", { timeZone }); return timeZone; } catch { return undefined; }
}

const day = (value: Date, timeZone?: string) => value.toLocaleDateString(formatLocale(), { day: "numeric", month: "short", timeZone });
const time = (value: Date, timeZone?: string) => value.toLocaleTimeString(formatLocale(), { hour: "2-digit", minute: "2-digit", timeZone });

/** "9 Sep · 8:00 PM – 9:30 PM" in the event's zone, or both dates when the event runs past midnight there. */
export function eventRange(startsAt: string, endsAt: string, timeZone?: string | null) {
  const zone = knownZone(timeZone);
  const start = new Date(startsAt);
  const end = new Date(endsAt);
  if (Number.isNaN(start.getTime())) return "";
  if (Number.isNaN(end.getTime())) return `${day(start, zone)} · ${time(start, zone)}`;
  return day(start, zone) === day(end, zone)
    ? `${day(start, zone)} · ${time(start, zone)} – ${time(end, zone)}`
    : `${day(start, zone)} · ${time(start, zone)} – ${day(end, zone)} · ${time(end, zone)}`;
}

const monthYear = (value: string) => {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(formatLocale(), { month: "short", year: "numeric" });
};

/** Timeline dates are calendar dates (no time zone); an open end reads "Present". */
export function timelineRange(start: string, end: string | null) {
  return `${monthYear(start)} – ${end ? monthYear(end) : t({ id: "profile.timeline.present", message: "Present" })}`;
}

/**
 * A member-typed profile URL as a safe `href`: absolute https only, no credentials, no control
 * characters. The server enforces the same on write, but rows that skipped the serializer (tenant
 * import, a /control/ edit) must never put `javascript:` or `data:` into a visitor's link.
 */
export function safeProfileHref(value?: string | null): string | undefined {
  const href = safePublicLink(value);
  return href && /^https:\/\//i.test(href) ? href : undefined;
}

/** Brand marks are not in the icon set, so links get a generic glyph and always carry a text label. */
export function linkPresentation(link: { kind: string; url: string }): { label: string; Icon: LucideIcon } {
  let host: string;
  try { host = new URL(link.url).hostname.replace(/^www\./, ""); } catch { host = ""; }
  const kind = link.kind.trim();
  const key = `${kind} ${host}`.toLowerCase();
  const Icon = /github|gitlab|codeberg/.test(key) ? FolderGit2
    : /twitter|x\.com|\bx\b|mastodon|bsky|threads|instagram|linkedin/.test(key) ? AtSign
      : /site|web|portfolio|blog/.test(key) ? Globe : Link2;
  return { label: kind || host || t`Link`, Icon };
}

const DOMAIN_ICONS: [RegExp, LucideIcon][] = [
  [/\bai\b|artificial/i, Sparkles], [/machine learning|\bml\b|data/i, BrainCircuit], [/robot/i, Bot],
  [/volunteer|community/i, HeartHandshake], [/web|software|code|program|app/i, Code],
  [/electronic|embedded|hardware|iot|fpga/i, Cpu], [/3d|print|fabricat/i, Printer],
  [/design|art|craft/i, Palette], [/wood|metal|mechanic|cnc/i, Wrench],
];

export function domainIcon(domain: string): LucideIcon {
  return DOMAIN_ICONS.find(([pattern]) => pattern.test(domain))?.[1] ?? Hash;
}

/** Level names, lazily: a module-level `t` would run before the catalogue loads and stay English. */
// Own ids (line-web-04a-r2 F3): Lingui gives equal text one id, and "Comfortable" is also the list-density option
// ("generous" in German), so a shared id would show the wrong word.
export const SKILL_LEVELS = () => [
  t({ id: "profile.skillLevel.familiar", message: "Familiar" }),
  t({ id: "profile.skillLevel.comfortable", message: "Comfortable" }),
  t({ id: "profile.skillLevel.fluent", message: "Fluent" }),
] as const;
export const skillLevelLabel = (level: number) => SKILL_LEVELS()[Math.min(Math.max(level, 1), 3) - 1];
