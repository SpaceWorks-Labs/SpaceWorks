import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { printNodes } from "../../../components/card-print/printWindow";
import { QrImage } from "./QrImage";

const LABEL_STOCK = { widthMm: 50, heightMm: 50 };

/** The container's own QR label (persona-fx-lending F2): shown and printed through the existing
 *  `qr/<id>/print` route that QrImage reads; many labels at once still go through a label batch. */
export function ContainerQrLabel({ qrId, label }: { qrId: number; label: string }) {
  const [shown, setShown] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const frame = useRef<HTMLDivElement>(null);
  async function print() {
    const image = frame.current?.querySelector("img");
    if (!image) return;
    const node = image.cloneNode(true) as HTMLElement;
    node.style.width = `${LABEL_STOCK.widthMm}mm`;
    node.style.height = `${LABEL_STOCK.heightMm}mm`;
    setBlocked(await printNodes([node], LABEL_STOCK, { title: label }) === "blocked");
  }
  return <section aria-label={t`Container label`} className="grid gap-2 rounded-md border border-line bg-surface p-2">
    <div className="flex flex-wrap items-center gap-2">
      <h4 className="title-section">{t`Container label`}</h4>
      <button type="button" className="desk-button-ghost" aria-expanded={shown} onClick={() => setShown(value => !value)}>{shown ? t`Hide label` : t`Show label`}</button>
      {shown ? <button type="button" className="desk-button" onClick={() => { void print(); }}>{t`Print label`}</button> : null}
    </div>
    {shown ? <div ref={frame} className="w-40 max-w-full"><QrImage qrId={qrId} label={label} /></div> : null}
    {blocked ? <p role="alert" className="text-xs text-danger">{t`The browser blocked the print window. Allow pop-ups for this site and try again.`}</p> : null}
    <p className="text-xs text-muted">{t`To print many labels at once, add containers to a batch in QR labels.`}</p>
  </section>;
}
