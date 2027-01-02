import { t } from "@lingui/core/macro";

import { knownZone } from "../../lib/format";

/** RFC 5545 weekday codes in calendar order, for the series form's weekday checkboxes. */
export const WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"] as const;

export const weekdayLabels = (): Record<(typeof WEEKDAYS)[number], string> => ({
  MO: t`Monday`, TU: t`Tuesday`, WE: t`Wednesday`, TH: t`Thursday`, FR: t`Friday`, SA: t`Saturday`, SU: t`Sunday`,
});

/** Tick or untick one weekday in a BYDAY list, keeping calendar order and any value the form does not show. */
export function toggleWeekday(byday: string, day: string, checked: boolean) {
  const picked = byday.split(",").map(part => part.trim().toUpperCase()).filter(Boolean).filter(part => part !== day);
  const next = checked ? [...picked, day] : picked;
  const rank = (part: string) => { const index = (WEEKDAYS as readonly string[]).indexOf(part); return index < 0 ? WEEKDAYS.length : index; };
  return next.sort((left, right) => rank(left) - rank(right)).join(",");
}

// Browsers list some zones under a name IANA retired (Chrome and Node offer "Asia/Calcutta"); people look for today's.
const RENAMED: Record<string, string> = {
  "Africa/Asmera": "Africa/Asmara", "America/Buenos_Aires": "America/Argentina/Buenos_Aires", "America/Catamarca": "America/Argentina/Catamarca", // i18n-ignore: time zone ids
  "America/Coral_Harbour": "America/Atikokan", "America/Cordoba": "America/Argentina/Cordoba", "America/Godthab": "America/Nuuk", // i18n-ignore: time zone ids
  "America/Indianapolis": "America/Indiana/Indianapolis", "America/Jujuy": "America/Argentina/Jujuy", "America/Louisville": "America/Kentucky/Louisville", // i18n-ignore: time zone ids
  "America/Mendoza": "America/Argentina/Mendoza", "Asia/Calcutta": "Asia/Kolkata", "Asia/Katmandu": "Asia/Kathmandu", "Asia/Rangoon": "Asia/Yangon", // i18n-ignore: time zone ids
  "Asia/Saigon": "Asia/Ho_Chi_Minh", "Atlantic/Faeroe": "Atlantic/Faroe", "Europe/Kiev": "Europe/Kyiv", "Pacific/Enderbury": "Pacific/Kanton", // i18n-ignore: time zone ids
  "Pacific/Ponape": "Pacific/Pohnpei", "Pacific/Truk": "Pacific/Chuuk", // i18n-ignore: time zone ids
};
const todaysName = (zone: string) => { const name = RENAMED[zone]; return name && knownZone(name) ? name : zone; };

/** Every IANA zone the browser knows, plus UTC and the current value (older browsers list only those). */
export function timeZoneChoices(current: string) {
  const intl = Intl as typeof Intl & { supportedValuesOf?: (key: "timeZone") => string[] };
  return [...new Set(["UTC", current, ...(intl.supportedValuesOf?.("timeZone") ?? []).map(todaysName)])].filter(Boolean).sort();
}

function zoneOffsetMs(instant: number, zone: string) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).formatToParts(new Date(instant)).map(part => [part.type, part.value]));
  return Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second) - instant;
}

/** The end of a local day in the series zone as an UNTIL value. The series anchor is zone-aware, so
 * RFC 5545 (and the server) require UNTIL in UTC (`...Z`); a floating UNTIL is refused. */
export function untilValue(localDate: string, zone: string) {
  const [year, month, day] = localDate.split("-").map(Number);
  const wall = Date.UTC(year, month - 1, day, 23, 59, 59);
  let instant = wall;
  try { instant = wall - zoneOffsetMs(wall, zone); } catch { /* unknown zone: read the day as UTC */ }
  return new Date(instant).toISOString().replace(/\.\d{3}/, "").replace(/[-:]/g, "");
}

/** The local date (YYYY-MM-DD) an UNTIL value falls on in the series zone. */
export function untilLocalDate(value: string, zone: string) {
  const match = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?$/.exec(value.trim().toUpperCase());
  if (!match) return "";
  const [, year, month, day, hour, minute, second, utc] = match;
  if (!utc) return `${year}-${month}-${day}`;
  const instant = Date.UTC(+year, +month - 1, +day, +hour, +minute, +second);
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(instant));
  } catch {
    return `${year}-${month}-${day}`;
  }
}
