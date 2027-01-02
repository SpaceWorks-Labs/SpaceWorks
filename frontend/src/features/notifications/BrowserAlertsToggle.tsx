import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { BellRing } from "lucide-react";
import { memberRequest, staffRequest } from "../../lib/api";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Key = { configured: boolean; public_key: string };
// `endpoint_in_use` is additive on the DELETE response (follow-up in apps/notifications); absent on older servers.
type Unsubscribed = { subscribed_browsers: number; endpoint_in_use?: boolean };
const SCOPE = "/browser-alerts/";

function keyBytes(base64url: string) {
  const padded = (base64url + "===".slice((base64url.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  return Uint8Array.from(atob(padded), char => char.charCodeAt(0));
}

/** X38: opt this browser in or out of notifications for this space (needs the deployment's VAPID key). */
export function BrowserAlertsToggle({ makerspaceId, member = false }: { makerspaceId: number; member?: boolean }) {
  // Decision 2263e: a member uses the same switch with their own session, never a staff one.
  const send = member ? memberRequest : staffRequest;
  const [key, setKey] = useState<Key | null>(null);
  const [subscribed, setSubscribed] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const supported = typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const path = `/notifications/browser-alerts/${makerspaceId}`;
  useEffect(() => {
    if (!supported) return;
    setSubscribed(null);
    let live = true;
    // Ask for the per-space state only when the deployment has a push key: without one the
    // state endpoint can only answer 404, which would surface as a console error on every visit.
    void send<Key>("/notifications/browser-alerts/key")
      .then(async (value) => {
        if (!value.configured) { if (live) setKey(value); return; }
        const state = await send<{ subscribed_browsers: number }>(path);
        const registration = await navigator.serviceWorker.getRegistration(SCOPE);
        const existing = await registration?.pushManager.getSubscription();
        if (live) { setKey(value); setSubscribed(Boolean(existing && state.subscribed_browsers > 0)); }
      }).catch(() => { if (live) setKey(null); });
    return () => { live = false; };
  }, [path, send, supported]);
  // Hidden while unsupported, while the deployment has no key, or while notifications.web_push is off (404).
  if (!supported || !key?.configured || subscribed === null) return null;
  const toggle = async () => {
    setBusy(true); setMessage("");
    try {
      const registration = await navigator.serviceWorker.register("/browser-alerts-sw.js", { scope: SCOPE, updateViaCache: "none" });
      const existing = await registration.pushManager.getSubscription();
      if (subscribed && existing) {
        const left = await send<Unsubscribed>(path, { method: "DELETE", body: JSON.stringify({ endpoint: existing.endpoint }) });
        // line-web-03-r2 F4: release the browser's push subscription only when the server says no space
        // still uses this endpoint. An absent field (older server) keeps it, as before. The server opt-out
        // already happened, so a browser that fails to release it does not turn the toggle back on.
        if (left?.endpoint_in_use === false) await existing.unsubscribe().catch(() => false);
        setSubscribed(false); setMessage(t`Browser notifications are off for this space.`);
      } else {
        if (await Notification.requestPermission() !== "granted") { setMessage(t`Your browser blocked notifications. Allow them in its site settings to turn this on.`); return; }
        const subscription = existing ?? await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key.public_key) });
        await send(path, { method: "POST", body: JSON.stringify(subscription.toJSON()) });
        setSubscribed(true); setMessage(t`This browser will show new messages from your inbox.`);
      }
    } catch {
      setMessage(t`Couldn't change browser notifications. Try again.`);
    } finally { setBusy(false); }
  };
  return <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-panel p-3 text-sm">
    <BellRing aria-hidden="true" className="size-4 text-brand-ink" />
    <span className="grow">{subscribed ? t`Browser notifications: on in this browser` : t`Browser notifications: off`}</span>
    <button type="button" className="desk-button" disabled={busy} onClick={() => void toggle()}>{busy ? <><BoxArt size={16} mono />{t`Working…`}</> : subscribed ? t`Turn off` : t`Turn on`}</button>
    {message ? <LiveStatus className="basis-full text-muted">{message}</LiveStatus> : null}
  </div>;
}
