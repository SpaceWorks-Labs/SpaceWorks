import { ph, plural, t } from "@lingui/core/macro";

type BookingRules = { minimum_minutes: number; maximum_minutes: number; lead_minutes: number; advance_days: number };

const days = (count: number) => plural(ph({ days: count }), { one: "# day", other: "# days" });
const hours = (count: number) => plural(ph({ hours: count }), { one: "# hour", other: "# hours" });

/** The largest whole unit that says it exactly: 2880 is "2 days", 90 is "1 hour 30 minutes" (screens-07 F13). */
export function bookingSpanText(total: number) {
  if (total >= 1440 && total % 1440 === 0) return days(total / 1440);
  const rest = total % 60;
  const minutes = plural(ph({ minutes: rest }), { one: "# minute", other: "# minutes" });
  if (total < 60) return minutes;
  const wholeHours = hours(Math.floor(total / 60));
  return rest ? t`${wholeHours} ${minutes}` : wholeHours;
}

/** Whole sentences with named placeholders (line-web-02-r2 F7), so a translator can reorder every part. */
export function bookingRulesText({ minimum_minutes, maximum_minutes, lead_minutes, advance_days }: BookingRules) {
  const minimum = bookingSpanText(minimum_minutes);
  const maximum = bookingSpanText(maximum_minutes);
  const lead = bookingSpanText(lead_minutes);
  const advance = days(advance_days);
  return lead_minutes > 0
    ? t`Book from ${minimum} to ${maximum}. Request at least ${lead} ahead, and up to ${advance} ahead.`
    : t`Book from ${minimum} to ${maximum}, up to ${advance} ahead.`;
}
