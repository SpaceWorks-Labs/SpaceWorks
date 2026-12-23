import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { saveStaffDownload } from "../../../lib/api/requests";

/** File links come only from the authorized immutable-answer projection. */
export function StageAnswerFiles({ eventId, value }: { eventId: number; value: unknown }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const route = new RegExp(`^/admin/events/${eventId}/stage-files/([1-9][0-9]*)/download/\\?`);
  const files = Array.isArray(value) ? value.flatMap(file => {
    if (!file || typeof file !== "object" || typeof file.download_url !== "string") return [];
    const path = file.download_url.replace(/^\/api\/v1/, "");
    const match = route.exec(path);
    return match ? [{ path, id: match[1] }] : [];
  }) : [];
  if (!files.length) return <p className="text-sm text-muted">{t`No file is available for your answer disclosure.`}</p>;
  return <div className="grid gap-2">{files.map((file, index) => <button key={file.path} type="button" className="desk-button justify-self-start" disabled={busy} onClick={async () => {
    const active = new AbortController(); controller.current = active; setBusy(true); setError(false);
    try {
      await saveStaffDownload(file.path, `stage-file-${file.id}`, {
        cache: "no-store", signal: active.signal,
      });
    } catch { if (!active.signal.aborted) setError(true); }
    finally { if (!active.signal.aborted) setBusy(false); }
  }}>{t`Download disclosed file ${ph({ number: index + 1 })}`}</button>)}
    {error ? <p role="alert">{t`This file could not be read. Your access or its retention period may have changed.`}</p> : null}</div>;
}
