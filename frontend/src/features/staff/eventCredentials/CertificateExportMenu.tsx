// The certificate studio's File menu: the print-ready PDF (bleed and crop marks are optional on a certificate) and the PNG,
// both drawn by the same engine as the issued certificate and proof-marked. Bulk issue stays on the existing issue pipeline.
import { t } from "@lingui/core/macro";
import { useState } from "react";

import type { CardDocument } from "../../../components/card-designer/cardTypes";
import { saveBlob } from "../../../components/card-designer/designerHistoryApi";
import { OverflowMenu } from "../../../components/ui/OverflowMenu";
import { exportDraft, type ExportOptions } from "./certificateStudioApi";
import type { PlannedRow } from "./issueApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const BLEED_MM = 3;

export function CertificateExportMenu({ eventId, document, artworkId, kind, sampleName, recipient, onShortcuts, checks, onChecks }: {
  eventId: number; document: CardDocument; artworkId: number | null; kind: string; sampleName: string; recipient: PlannedRow | null;
  onShortcuts: () => void; checks: number; onChecks: () => void;
}) {
  const [message, setMessage] = useState<{ tone: "info" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(options: ExportOptions, name: string, done: string) {
    setBusy(true); setMessage(null);
    try {
      saveBlob(await exportDraft(eventId, { document, artworkId, kind, sampleName, recipient }, options), name);
      setMessage({ tone: "info", text: done });
    } catch (error) { setMessage({ tone: "error", text: error instanceof Error ? error.message : t`The export couldn't be made.` }); }
    finally { setBusy(false); }
  }
  const exports = [
    { label: t`Print-ready PDF`, onClick: () => void run({ format: "pdf", bleedMm: 0, cropMarks: false }, "certificate.pdf", t`Print-ready PDF at the paper size. Proofs carry the PREVIEW mark; issued certificates are clean.`) },
    { label: t`Print-ready PDF with bleed and crop marks`, onClick: () => void run({ format: "pdf", bleedMm: BLEED_MM, cropMarks: true }, "certificate-print.pdf",
      t`Print-ready PDF with ${BLEED_MM} mm bleed and crop marks. Proofs carry the PREVIEW mark.`) },
    { label: t`PNG (300 dpi)`, onClick: () => void run({ format: "png", bleedMm: 0, cropMarks: false }, "certificate.png", t`300 dpi PNG at the paper size.`) },
    { label: t`PNG with bleed (300 dpi)`, onClick: () => void run({ format: "png", bleedMm: BLEED_MM, cropMarks: false }, "certificate-bleed.png",
      t`300 dpi PNG with ${BLEED_MM} mm bleed, for online print services.`) },
  ].map((action) => ({ ...action, disabled: busy }));
  const actions = [...exports, { label: checks ? t`Checks (${checks} to look at)` : t`Checks (all passed)`, onClick: onChecks },
    { label: t`Keyboard shortcuts`, onClick: onShortcuts }];
  return <>
    <OverflowMenu label={t`File`} showLabel actions={actions} />
    {message ? message.tone === "error" ? <p role="alert" className="basis-full text-sm text-danger">{message.text}</p>
      : <LiveStatus className="basis-full text-sm text-muted">{message.text}</LiveStatus> : null}
  </>;
}
