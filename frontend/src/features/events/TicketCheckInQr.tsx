import { t } from "@lingui/core/macro";
import { useEffect, useState, type ReactNode } from "react";

import { memberRequestBlob } from "../../lib/api";

/**
 * persona-fx-public F4: the check-in QR shown on the ticket page itself, not only inside the PNG download.
 * `<img src>` cannot carry the session, so the SVG is fetched once and shown through an object URL that is
 * revoked when it is replaced or the ticket leaves the screen. Any failure keeps the `fallback` mark.
 */
export function TicketCheckInQr({ makerspaceId, registrationId, eventTitle, fallback }: {
  makerspaceId: number; registrationId: number; eventTitle: string; fallback: ReactNode;
}) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    let url: string | null = null;
    Promise.resolve().then(() => memberRequestBlob(`/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}/qr`))
      .then(blob => { if (cancelled) return; url = URL.createObjectURL(blob); setSrc(url); })
      .catch(() => { if (!cancelled) setSrc(null); });
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); setSrc(null); };
  }, [makerspaceId, registrationId]);
  if (!src) return <>{fallback}</>;
  return <img src={src} alt={t`Check-in QR code for ${eventTitle}`} className="h-full w-full rounded-xl bg-white object-contain p-1" />;
}
