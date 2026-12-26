import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { currentSessionContext, type SessionContext } from "../../lib/api/sessionContext";
import { clearAccountSessions, SIGN_OUT_TIMEOUT_MS } from "../../lib/api/sessionTokens";
import { isRetryable } from "../../lib/api/errors";
import { listQueues, stopQueue, wipeQueueIfSynced } from "../kiosk/offlineQueueStore";
import { BoxArt } from "../../components/BoxSpinner";
import { ConfirmDialog } from "../../components/ui";

/** Ends every session, or rejects after the time limit of the ordinary sign-out, also when a token refresh hangs. */
function endEverySession(context: SessionContext) {
  const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
  const late = new Promise<never>((_resolve, reject) => { signal.addEventListener("abort", () => reject(signal.reason), { once: true }); });
  return Promise.race([staffRequest<void>("/auth/logout-all", { method: "POST", credentials: "include", signal }, context), late]);
}

export function SignOutEverywhere({ signInHref, onSignedOut }: { signInHref: string; onSignedOut?: () => void }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [pending, setPending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const signOut = async () => {
    setConfirming(false); setPending(true); setError("");
    const context = currentSessionContext();
    try {
      await endEverySession(context);
      const owner = await clearAccountSessions(context);
      // Also clear providers supplied outside SessionBoundary (including embeds).
      client.clear();
      // Station leases belong to their operator account, independently of cookies. A queue still holding unsynced
      // handovers is stopped, not deleted: it grants no offline authority any more and stays for staff to record
      // online (decision 2177, persona-fx-lending-r3 F1). Fully synced queues are deleted.
      await listQueues().then(queues => Promise.all(queues.filter(queue => owner && String(queue.lease.actor_id) === owner)
        .map(async queue => { if (!await wipeQueueIfSynced(queue.scope)) await stopQueue(queue.scope, "signed_out"); })))
        .catch(() => undefined);
      onSignedOut?.();
      // Drop stale section/return URLs and router state along with queued UI actions.
      void navigate(signInHref, { replace: true, state: null });
    } catch (failure) {
      // Without an answer the server may or may not have ended the sessions: claim neither (review packs DGKL P5).
      setError(failure instanceof Error && !isRetryable(failure) ? failure.message
        : t`We couldn't confirm the sign-out. You may still be signed in here and on your other devices. Check the connection and try again.`);
    } finally { setPending(false); }
  };
  return <section className="grid gap-3" aria-label={t`Sign out everywhere`}>
    <p className="text-sm text-muted">{t`End this account’s sessions on every browser and device.`}</p>
    <button type="button" className="desk-button" disabled={pending} onClick={() => { setError(""); setConfirming(true); }}>
      {pending ? <><BoxArt size={16} mono />{t`Signing out…`}</> : t`Sign out everywhere`}
    </button>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    {confirming ? <ConfirmDialog open title={t`Sign out everywhere?`} confirmLabel={t`Sign out everywhere`}
      message={t`You'll be signed out here and on every other browser and device, and will need to sign in again on each one. Browser notifications stop too; turn them on again afterwards where you want them.`}
      onCancel={() => setConfirming(false)} onConfirm={() => void signOut()} /> : null}
  </section>;
}
