import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useState } from "react";

import { memberRequestBlob } from "../../lib/api";

export type TicketQr = { state: "idle" | "loading" | "loaded" | "failed"; src: string | null; retry: () => void };

/**
 * persona-fx-public F4 / r2 F3: the check-in QR shown on the ticket page itself, not only inside the PNG download.
 * `<img src>` cannot carry the session, so the SVG is fetched once and shown through an object URL that is revoked
 * when it is replaced or the ticket leaves the screen. The page reads `state` so it never says "Show this code"
 * while no code is on screen, and can offer Try again after a failed load (weak signal at the door).
 */
export function useTicketQr(makerspaceId: number | undefined, registrationId: number, enabled: boolean): TicketQr {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<{ key: string; src: string } | null>(null);
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const key = `${makerspaceId}:${registrationId}:${attempt}`;
  useEffect(() => {
    if (!enabled || !makerspaceId) return;
    let cancelled = false;
    let url: string | null = null;
    Promise.resolve().then(() => memberRequestBlob(`/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}/qr`))
      .then(blob => { if (cancelled) return; url = URL.createObjectURL(blob); setLoaded({ key, src: url }); })
      .catch(() => { if (!cancelled) setFailedKey(key); });
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [enabled, makerspaceId, registrationId, key]);
  const retry = useCallback(() => setAttempt(value => value + 1), []);
  if (!enabled || !makerspaceId) return { state: "idle", src: null, retry };
  if (loaded?.key === key) return { state: "loaded", src: loaded.src, retry };
  return { state: failedKey === key ? "failed" : "loading", src: null, retry };
}

export function TicketCheckInQrImage({ src, eventTitle }: { src: string; eventTitle: string }) {
  return <img src={src} alt={t`Check-in QR code for ${eventTitle}`} className="h-full w-full rounded-xl bg-white object-contain p-1" />;
}
