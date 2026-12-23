import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useState } from "react";
import { useStatusAnnouncement } from "../components/ui/EmptyState";

export type CopyStatus = "idle" | "copied" | "failed";

/**
 * Copy text to the clipboard and say what happened (P4-F7, P6-F14).
 *
 * The clipboard can refuse (non-secure context, kiosk browser, dismissed permission), so a
 * failure is caught and reported with a "select it and copy" hint instead of an unhandled
 * rejection. The outcome is announced through the single LiveAnnouncer (2086); `role` is the
 * fallback for a screen rendered outside it. "Copied" goes back to idle after `resetMs`.
 */
export function useCopyText(failedHint = t`Couldn't copy. Select the text and copy it yourself.`, resetMs = 4000) {
  const [status, setStatus] = useState<CopyStatus>("idle");
  useEffect(() => {
    if (status !== "copied") return;
    const timer = window.setTimeout(() => setStatus("idle"), resetMs);
    return () => window.clearTimeout(timer);
  }, [status, resetMs]);
  const copy = useCallback(async (text: string) => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(text);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
  }, []);
  const message = status === "copied" ? t`Copied.` : status === "failed" ? failedHint : "";
  const role = useStatusAnnouncement(message || undefined);
  return { status, copy, message, role };
}
