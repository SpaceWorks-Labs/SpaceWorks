import { isoToWallTime, wallTimeToIso } from "../../lib/format";

const minute = (iso: string) => Math.floor(Date.parse(iso) / 60_000);

/**
 * A time as a form holds it: the text on the clock of `timeZone`, or the instant itself (ending in Z) when that text
 * would read back as another one. That happens in the hour that comes twice in autumn: the text means the first
 * (decision 2339), so a stored second one is kept as it is until someone types over it.
 */
export function formTime(iso: string | null | undefined, timeZone?: string): string {
  const wall = isoToWallTime(iso, timeZone);
  return iso && wall && wallTimeToIso(wall, timeZone) !== new Date(iso).toISOString() ? new Date(iso).toISOString() : wall;
}

/** The instant a form's time stands for; undefined while it is not a whole date and time. */
export function formInstant(text: string, timeZone?: string): string | undefined {
  return text.endsWith("Z") ? text : wallTimeToIso(text, timeZone);
}

/** The text on the clock, whichever way the form holds the time. */
export function formWall(text: string, timeZone?: string): string {
  return text.endsWith("Z") ? isoToWallTime(text, timeZone) : text;
}

/** Which of the two an instant is when its clock time comes twice that night; null on every other night. */
export function twiceThatNight(iso: string | null, timeZone?: string): "first" | "second" | null {
  const wall = isoToWallTime(iso, timeZone);
  const first = iso && wall ? wallTimeToIso(wall, timeZone) : undefined;
  if (!iso || !first) return null;
  if (minute(iso) > minute(first)) return "second";
  // Clocks go back by an hour nearly everywhere, by 30 minutes on Lord Howe Island and by two hours at Troll.
  const again = [30, 60, 120].some(minutes => isoToWallTime(new Date(Date.parse(first) + minutes * 60_000).toISOString(), timeZone) === wall);
  return again ? "first" : null;
}
