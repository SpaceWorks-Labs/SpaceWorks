import { t } from "@lingui/core/macro";
import { useState } from "react";
import QrScanner from "../../../components/ui/QrScanner";
import { staffRequest } from "../../../lib/api";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";

export function HandoverBoxScan({ code, onCode, makerspaceId }: { code: string; onCode: (code: string, source: "manual" | "camera") => void; makerspaceId: number }) {
  const [input, setInput] = useState("");
  const [scanner, setScanner] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function scan(payload: string, source: "manual" | "camera") {
    setBusy(true); setError(""); onCode("", source);
    try {
      const result = await staffRequest<{ qr: { makerspace: number }; target: { type: string; code?: string } }>("/admin/qr/resolve", { method: "POST", body: JSON.stringify({ payload: payload.trim() }) });
      if (result.qr?.makerspace !== makerspaceId) throw new Error(t`Scan a container from this makerspace.`);
      if (result.target.type !== "box" || !result.target.code) throw new Error(t`Scan a box/container QR.`);
      onCode(result.target.code, source); setScanner(false);
    } catch (cause) { setError(cause instanceof Error ? cause.message : t`Could not check the box QR.`); }
    finally { setBusy(false); }
  }
  return <div className="grid gap-3">
    <p>{t`Scan the container for this handover.`}</p>
    <button className="desk-button-primary" type="button" disabled={busy} onClick={() => setScanner(true)}>{t`Scan box QR`}</button>
    <label className="grid gap-1">{t`Box QR payload`}<input className="desk-input w-full" autoComplete="off" disabled={busy} value={input} onChange={event => { setInput(event.target.value); onCode("", "manual"); }} /></label>
    <button className="desk-button" type="button" disabled={busy || !input.trim()} onClick={() => void scan(input, "manual")}>{t`Check box QR`}</button>
    {code ? <LiveStatus className="[overflow-wrap:anywhere]">{t`Verified box: ${code}`}</LiveStatus> : null}
    {error ? <p role="alert" className="text-danger">{error}</p> : null}
    {scanner ? <QrScanner feedback={error ? <p role="alert">{error}</p> : busy ? <LogoLoader label={t`Checking container…`} size={48} className="min-h-16 py-3" /> : null} onScan={payload => { if (busy) return false; void scan(payload, "camera"); }} onClose={() => setScanner(false)} /> : null}
  </div>;
}
