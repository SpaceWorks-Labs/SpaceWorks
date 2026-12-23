import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { useCertificateArtwork } from "./eventsCertificateDesignerApi";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

/**
 * Shows the private certificate artwork back to the designer. The bytes need the staff session,
 * so they are fetched as a blob and shown through an object URL, revoked whenever the artwork
 * changes or the designer unmounts so a replaced image never lingers in memory.
 */
export function CertificateArtworkPreview({ eventId, artworkId }: { eventId: number; artworkId: number }) {
  const artwork = useCertificateArtwork(eventId, artworkId);
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!artwork.data) { setSrc(""); return; }
    const url = URL.createObjectURL(artwork.data);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [artwork.data]);
  if (artwork.isError) return <p className="text-sm text-muted">{t`The artwork preview is unavailable. It is still attached and appears in the PDF preview.`}</p>;
  if (!src) return <LiveStatus as="div"><span className="sr-only">{t`Loading certificate artwork…`}</span><LogoLoader size={48} className="min-h-40 py-3" /></LiveStatus>;
  return <img className="max-h-64 w-full rounded-lg border border-line bg-surface object-contain" src={src} alt={t`Certificate artwork`} />;
}
