import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

export function countdownText(startsAt: string, endsAt: string, now: number) {
  const starts = Date.parse(startsAt); const ends = Date.parse(endsAt);
  if (!Number.isFinite(starts) || !Number.isFinite(ends)) return "";
  if (now >= ends) return t`Event ended`;
  if (now >= starts) return t`Happening now`;
  const minutes = Math.ceil((starts - now) / 60_000);
  if (minutes >= 1440) return t`Starts in ${ph({ days: Math.floor(minutes / 1440) })}d ${ph({ hours: Math.floor((minutes % 1440) / 60) })}h`;
  if (minutes >= 60) return t`Starts in ${ph({ hours: Math.floor(minutes / 60) })}h ${ph({ minutes: minutes % 60 })}m`;
  return t`Starts in ${minutes}m`;
}

export function EventCountdown({ startsAt, endsAt }: { startsAt: string; endsAt: string }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  return <p className="text-sm font-semibold text-brand-ink">{countdownText(startsAt, endsAt, now)}</p>;
}
