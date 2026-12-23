import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { Copy, Download, Link, QrCode, RefreshCw } from "lucide-react";
import writerWasmUrl from "zxing-wasm/writer/zxing_writer.wasm?url";
import { ConfirmDialog } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { eventErrorText } from "../../staff/eventUi";
import { useCreateShortLink, useRegenerateShortLink, useShortLink, type ShortLinkVisitDay } from "./shortLinkApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";

/** Decorative 30-day sparkline; the visible total carries the information. */
export function VisitSparkline({ days }: { days: ShortLinkVisitDay[] }) {
  const max = Math.max(1, ...days.map(day => day.count));
  const step = days.length > 1 ? 120 / (days.length - 1) : 0;
  const points = days.map((day, index) => `${(index * step).toFixed(1)},${(28 - (day.count / max) * 26).toFixed(1)}`).join(" ");
  return <svg aria-hidden="true" focusable="false" viewBox="0 0 120 30" className="h-8 w-32 text-brand-ink">
    <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
  </svg>;
}

function useQrImage(value: string | null, open: boolean) {
  const [image, setImage] = useState<{ url: string; value: string } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open || !value) return;
    let active = true; let objectUrl: string | undefined;
    setImage(null); setError("");
    void import("zxing-wasm/writer").then(async writer => {
      writer.setZXingModuleOverrides({ locateFile: () => writerWasmUrl });
      const result = await writer.writeBarcode(value, { format: "QRCode", scale: 6, addQuietZones: true });
      if (!result.image) throw new Error(t`QR image unavailable`);
      if (active) { objectUrl = URL.createObjectURL(result.image); setImage({ url: objectUrl, value }); }
    }).catch(() => { if (active) setError(t`Couldn't create the QR image. Copy the link instead.`); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [open, value]);
  return { image: image?.value === value ? image.url : null, error };
}

/** The event's short /e/<code> link: copy, QR, regenerate (with a confirm) and 30-day visits. */
export function ShortLinkCard({ eventId, published }: { eventId: number; published: boolean }) {
  const query = useShortLink(eventId);
  const create = useCreateShortLink(eventId);
  const regenerate = useRegenerateShortLink(eventId);
  const [confirming, setConfirming] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [message, setMessage] = useState("");
  const link = query.data;
  const qr = useQrImage(link?.url ?? null, qrOpen);
  const recent = link?.visits_30d.reduce((sum, day) => sum + day.count, 0) ?? 0, total = link?.total_visits ?? 0;
  const error = create.error ?? regenerate.error ?? query.error;
  // Off for this space (events.short_links): the card is not offered at all.
  if (query.error instanceof StructuredApiError && query.error.status === 404) return null;
  return <section aria-labelledby={`short-link-${eventId}`} className="grid min-w-0 gap-3 rounded-xl border border-line bg-panel p-4">
    <h3 id={`short-link-${eventId}`} className="title-section flex items-center gap-2"><Link aria-hidden="true" size={18} />{t`Short link`}</h3>
    {query.isLoading ? <LogoLoader size={48} className="min-h-16 py-3" /> : null}
    {error ? <p role="alert" className="text-sm text-danger">{eventErrorText(error)}</p> : null}
    {link && !link.url ? <div className="grid gap-2">
      <p className="text-sm text-muted">{published ? t`Make a short link to put on posters and chats. It always opens this event.` : t`Publish the event first; a short link only opens a published event.`}</p>
      <button type="button" className="desk-button justify-self-start" disabled={!published || create.isPending} onClick={() => create.mutate()}>{create.isPending ? <><BoxArt size={16} mono />{t`Making link…`}</> : t`Create short link`}</button>
    </div> : null}
    {link?.url ? <div className="grid gap-3">
      <a className="min-h-11 break-all py-2 font-semibold text-brand-ink underline" href={link.url}>{link.url}</a>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button" onClick={() => { void Promise.resolve().then(() => navigator.clipboard.writeText(link.url ?? "")).then(() => setMessage(t`Short link copied.`)).catch(() => setMessage(t`Couldn't copy. Select the link above to copy it.`)); }}><Copy size={20} aria-hidden="true" />{t`Copy link`}</button>
        <button type="button" className="desk-button" aria-expanded={qrOpen} onClick={() => setQrOpen(open => !open)}><QrCode size={20} aria-hidden="true" />{qrOpen ? t`Hide QR code` : t`Show QR code`}</button>
        <button type="button" className="desk-button" onClick={() => setConfirming(true)}><RefreshCw size={20} aria-hidden="true" />{t`Make a new link`}</button>
      </div>
      <p role="status" className="text-sm text-muted">{message}</p>
      {qrOpen ? <div className="grid justify-items-start gap-2">
        {qr.image ? <><img src={qr.image} alt={t`QR code for ${ph({ url: link.url })}`} width={200} height={200} className="max-w-full" />
          <a className="desk-button" href={qr.image} download="event-short-link-qr.png"><Download size={20} aria-hidden="true" />{t`Download QR PNG`}</a></>
          : qr.error ? <p role="alert" className="text-sm text-danger">{qr.error}</p> : <p>{t`Creating QR code…`}</p>}
      </div> : null}
      <div className="flex flex-wrap items-center gap-3">
        <VisitSparkline days={link.visits_30d} />
        <p className="text-sm tabular-nums">{plural(recent, { one: `# visit in the last 30 days · ${total} in total`, other: `# visits in the last 30 days · ${total} in total` })}</p>
      </div>
      <p className="text-xs text-muted">{t`Visits are counted without storing who visited.`}</p>
    </div> : null}
    <ConfirmDialog open={confirming} tone="danger" title={t`Make a new short link?`} message={t`The old link stops working straight away.`}
      confirmLabel={t`Make new link`} pending={regenerate.isPending} onCancel={() => setConfirming(false)}
      onConfirm={() => regenerate.mutate(undefined, { onSettled: () => setConfirming(false) })} />
  </section>;
}
