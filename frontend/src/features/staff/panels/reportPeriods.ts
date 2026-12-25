import { addDays, addMonths, todayIn } from "../schedule/scheduleDates";

/** First and last day of a preset, counted from today in the space's own time zone ("month" = this month so far). */
export function presetRange(preset: string, timeZone: string) {
  const today = todayIn(timeZone);
  const thisMonth = addMonths(today, 0);
  if (preset === "month") return { start: thisMonth, end: today };
  if (preset === "last_month") return { start: addMonths(today, -1), end: addDays(thisMonth, -1) };
  return { start: addDays(today, 1 - Number(preset)), end: today };
}
