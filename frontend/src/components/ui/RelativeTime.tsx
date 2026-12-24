import { formatLocale } from "../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
export type RelativeTimeProps = { date: string | number | Date; now?: string | number | Date;
  /** Also print the exact date and time: audit-grade records must not hide it behind a hover title, which touch screens never show. */
  exact?: boolean;
  /** The form used inside a sentence ("Due in 2 days"). Its own messages: lower-casing a translation breaks German nouns. */
  inline?: boolean };
export function formatRelativeTime(date: Date, now: Date, inline = false): string {
  const delta = date.getTime() - now.getTime();
  if (!Number.isFinite(delta)) return t`Unknown time`;
  const minutes = Math.round(Math.abs(delta) / 60000);
  const dayStart = (value: Date) => Date.UTC(value.getFullYear(), value.getMonth(), value.getDate());
  const days = Math.round((dayStart(date) - dayStart(now)) / 86400000);
  if (days === -1 && Math.abs(delta) >= 12 * 3600000) return inline ? t`yesterday` : t`Yesterday`;
  if (days === 1 && Math.abs(delta) >= 12 * 3600000) return inline ? t`tomorrow` : t`Tomorrow`;
  if (days <= -2) return plural(ph({ days: -days }), { one: "# day ago", other: "# days ago" });
  if (days >= 2) return inline ? plural(days, { one: "in # day", other: "in # days" }) : plural(days, { one: "In # day", other: "In # days" });
  if (minutes < 1) return inline ? t`just now` : t`Just now`;
  if (minutes < 60) return delta < 0 ? t`${minutes} min ago` : inline ? t`in ${minutes} min` : t`In ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (delta < 0) return plural(hours, { one: "# hour ago", other: "# hours ago" });
  return inline ? plural(hours, { one: "in # hour", other: "in # hours" }) : plural(hours, { one: "In # hour", other: "In # hours" });
}
export function RelativeTime({ date, now, exact = false, inline = false }: RelativeTimeProps) {
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (now !== undefined) return;
    setClock(Date.now());
    const timer = setInterval(() => setClock(Date.now()), 60000);
    return () => clearInterval(timer);
  }, [now]);
  const parsed = new Date(date);
  if (Number.isNaN(parsed.getTime())) return <span>{t`Unknown time`}</span>;
  return <time dateTime={parsed.toISOString()} title={parsed.toLocaleString(formatLocale())}>
    {formatRelativeTime(parsed, new Date(now ?? clock), inline)}{exact ? <span className="text-muted"> · {parsed.toLocaleString(formatLocale())}</span> : null}</time>;
}
