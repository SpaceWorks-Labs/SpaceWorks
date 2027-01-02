import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { Callout } from "../ui/Callout";

// These screens carry their own offline handling (queued scans, kiosk command queue).
const OWN_OFFLINE_STATE = /(^|\/)(kiosk|display|stats\/tv|event-check-in|scanner)(\/|$)/;

/** One shell-level offline notice for the installable staff console and member area, so
 * requests failing one by one are explained once. The live region is always mounted, so the
 * notice is announced once when it appears, and simply leaves when the connection returns. */
export function OfflineNotice() {
  const { pathname } = useLocation();
  const [online, setOnline] = useState(() => typeof navigator === "undefined" || navigator.onLine !== false);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine !== false);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => { window.removeEventListener("online", update); window.removeEventListener("offline", update); };
  }, []);
  const show = !online && !OWN_OFFLINE_STATE.test(pathname);
  return <div aria-live="polite" className={show ? "mb-5" : undefined}>
    {show ? <Callout size="banner" tone="warn" lead={t`You are offline.`}
      body={t`Pages you have open stay readable, but nothing can be saved or refreshed until the connection returns.`} /> : null}
  </div>;
}
