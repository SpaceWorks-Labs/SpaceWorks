import { CenteredCardLayout } from "../../../components/layouts";
import { LayoutFrame } from "../../../components/layouts/LayoutFrame";
import { LogoLoader } from "../../../components/LogoLoader";
import { registerOwnFirebaseWorker } from "./firebaseRegistration";
import { t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { memberRequest } from "../../../lib/api";
import { beginFirebaseBridge, disableFirebaseForSpace } from "./firebaseBridge";
import { ErrorBlock } from "../../../components/ui";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";

type PublicConfig = { api_key: string; auth_domain: string; project_id: string; app_id: string; messaging_sender_id: string; vapid_public_key: string };
/** Set just before the reload that hands this page to its own worker, so "Enable" carries on afterwards, once. */
const RESUME_KEY = "spaceworks.firebase.resume";
const takeResume = (id: number) => {
  try { const saved = sessionStorage.getItem(RESUME_KEY); sessionStorage.removeItem(RESUME_KEY); return Boolean(id) && saved === String(id); } catch { return false; }
};
const supported = () => typeof Notification !== "undefined" && "serviceWorker" in navigator;

/** A state with nothing to press here still names itself and offers the way back. */
function BridgeNotice({ error, children }: { error?: React.ReactNode; children?: React.ReactNode }) {
  return <CenteredCardLayout title={t`Browser notifications`} state={{ status: "ready" }} media={{ icon: "Info", tone: "neutral" }}
    body={children} content={error} primary={{ label: t`Back to your account`, href: "/member" }} />;
}

/** Top-level page controlled only by /firebase-alerts/ worker; no nonce or FID enters the URL. */
export function FirebaseBridgePage() {
  const queryClient = useQueryClient();
  const bridge = useRef<{ dispose(): void } | null>(null);
  const generation = useRef(0);
  useEffect(() => () => { generation.current++; bridge.current?.dispose(); bridge.current = null; }, []);
  const raw = new URLSearchParams(location.search).get("space") ?? "";
  const id = /^[1-9][0-9]{0,9}$/.test(raw) ? Number(raw) : 0;
  const config = useQuery({ queryKey: ["firebase-browser-config", id], queryFn: () => memberRequest<{ configured: boolean; config: PublicConfig | null }>(`/notifications/browser-firebase/${id}/config`), enabled: Boolean(id), retry: false });
  const [message, setMessage] = useState(""), [busy, setBusy] = useState(false);
  const resume = useRef<boolean | null>(null);
  async function enable(resumed = false) {
    const value = config.data?.config; if (!value || !id) return;
    if (!supported()) { setMessage(t`This browser can't show notifications. Try another browser, or add this site to your home screen first.`); return; }
    setBusy(true); setMessage(""); const current = ++generation.current;
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        if (generation.current === current) setMessage(permission === "denied"
          ? t`Notifications are blocked for this site. Allow them in your browser's site settings, then try again.`
          : t`Notifications were not allowed. Press Enable notifications and choose Allow.`);
        return;
      }
      const registration = await registerOwnFirebaseWorker();
      if (!navigator.serviceWorker.controller || navigator.serviceWorker.controller.scriptURL !== registration.active?.scriptURL) {
        if (resumed) throw new Error("worker");
        try { sessionStorage.setItem(RESUME_KEY, String(id)); } catch { /* Without storage the person presses Enable once more. */ }
        location.reload(); return;
      }
      bridge.current?.dispose();
      const opened = await beginFirebaseBridge(id, { apiKey: value.api_key, authDomain: value.auth_domain, projectId: value.project_id, appId: value.app_id, messagingSenderId: value.messaging_sender_id }, value.vapid_public_key, () => { void queryClient.invalidateQueries({ queryKey: ["notifications-inbox", id] }); void queryClient.invalidateQueries({ queryKey: ["notifications-unread", id] }); });
      if (generation.current !== current) { opened.dispose(); return; }
      bridge.current = opened;
      setMessage(t`Browser notifications are ready. You can return to your account.`);
    } catch { if (generation.current === current) setMessage(t`Browser notifications could not be enabled. Try again in a moment.`); }
    finally { if (generation.current === current) setBusy(false); }
  }
  async function disable() {
    const value = config.data?.config; if (!value || !id) return;
    setBusy(true); setMessage("");
    try {
      await disableFirebaseForSpace(id, { apiKey: value.api_key, authDomain: value.auth_domain, projectId: value.project_id, appId: value.app_id, messagingSenderId: value.messaging_sender_id }, value.vapid_public_key);
      bridge.current?.dispose(); bridge.current = null;
      setMessage(t`Browser notifications are off for this space.`);
    } catch { setMessage(t`Browser notifications could not be disabled. Try again.`); }
    finally { setBusy(false); }
  }
  const ready = Boolean(config.data?.configured && config.data.config);
  useEffect(() => {
    resume.current ??= takeResume(id);
    if (ready && resume.current) { resume.current = false; void enable(true); }
  // The one-shot flag, not `enable`'s identity, decides whether this runs.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, id]);
  if (!id) return <BridgeNotice><p role="alert">{t`Choose a makerspace before enabling notifications. Open its notification settings from your account.`}</p></BridgeNotice>;
  if (config.isPending) return <LogoLoader label={t`Loading notification settings…`} />;
  // 403/404 means web push is off or not offered for this space: that is "unavailable", not an outage to retry.
  // Any other refusal keeps its explanation without a Retry; only an outage is retried (decision 588).
  const status = (config.error as { status?: unknown } | null)?.status;
  const unavailable = status === 403 || status === 404;
  if (config.error && !unavailable) return <BridgeNotice error={<ErrorBlock error={config.error} onRetry={() => { void config.refetch(); }} />} />;
  if (unavailable || !config.data?.configured) return <BridgeNotice><p role="alert">{t`Browser notifications are unavailable for this space.`}</p></BridgeNotice>;
  return <LayoutFrame standalone width="narrow"><div className="desk-panel grid gap-3 p-5"><h1 className="title-panel">{t`Browser notifications`}</h1>
    <p>{t`Allow notifications to receive a generic notice when your inbox changes.`}</p>
    <button type="button" className="desk-button-primary min-h-11 w-fit" disabled={busy} onClick={() => void enable()}>{busy ? <><BoxArt size={16} mono />{t`Working…`}</> : t`Enable notifications`}</button>
    <button type="button" className="desk-button min-h-11 w-fit" disabled={busy} onClick={() => void disable()}>{t`Disable notifications for this space`}</button>
    {message ? <LiveStatus>{message}</LiveStatus> : null}<a className="desk-button-ghost min-h-11 w-fit" href="/member">{t`Return to your account`}</a>
  </div></LayoutFrame>;
}





