import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useRef, useState } from "react";
import { API_V1_URL } from "../../lib/api";
import type { KioskBootstrap, KioskLease, KioskWorkPackage } from "./kioskApi";
import { queueExpired, unsyncedCommands, type OfflineQueue } from "./offlineQueueTypes";
import { listQueues, loadQueue, saveWorkPackage, wipeQueue, wipeQueueIfSynced } from "./offlineQueueStore";
import { replayQueue } from "./kioskReplayClient";

export async function registerKioskSync() {
  if (!("serviceWorker" in navigator)) return;
  // ready can remain pending forever on a dev page without a worker.
  const registration = await navigator.serviceWorker.getRegistration();
  const sync = (registration as ServiceWorkerRegistration & {
    sync?: { register: (tag: string) => Promise<void> };
  } | undefined)?.sync;
  await sync?.register("spaceworks-kiosk-replay");
}

export function useKioskQueue(token: string, slug?: string, recoveryId?: string | null) {
  const [queue, setQueue] = useState<OfflineQueue | null>(null);
  const [online, setOnline] = useState(false);
  const [storageError, setStorageError] = useState<string | null>(null);
  const [restored, setRestored] = useState(false);
  // Every stored queue of this Station, selected or not, so a lock can never miss unsynced work (persona-fx-lending-r2 F3).
  const [stored, setStored] = useState<OfflineQueue[]>([]);
  const generation = useRef(0);
  const scope = queue?.scope;
  const apiBase = queue?.apiBase ?? API_V1_URL;

  useEffect(() => {
    generation.current += 1;
    let active = true;
    setQueue(null); setRestored(false); setStorageError(null);
    void listQueues(() => {
      if (active) setStorageError(t`An unreadable offline handover was cleared. Reconnect to load it again.`);
    }).then((queues) => {
      const station = queues.filter((item) => item.token === token && (!slug || item.session.makerspace.slug === slug));
      if (active) setStored(station);
      const selected = station.filter((item) => !recoveryId || item.commands.some((command) => command.recoveryReplayId === recoveryId));
      // Never choose between two human shifts implicitly.
      if (active && selected.length === 1) { setQueue(selected[0]); setRestored(true); }
    }).catch(() => { if (active) setStorageError(t`Encrypted offline storage is unavailable. Continue online.`); });
    return () => { active = false; };
  }, [token, slug, recoveryId]);

  const relist = useCallback(async () => {
    const queues = await listQueues();
    setStored(queues.filter((item) => item.token === token && (!slug || item.session.makerspace.slug === slug)));
  }, [token, slug]);

  const refresh = useCallback(async () => {
    if (scope) {
      const active = generation.current;
      const state = await loadQueue(scope);
      if (generation.current !== active) return;
      setQueue(state);
      if (!state) setRestored(true); // expired/revoked cached authority also drops memory grants
    }
  }, [scope]);
  const retry = useCallback(async () => {
    if (!scope) return;
    try { await replayQueue(scope); await refresh(); }
    catch { setStorageError(t`Replay could not start. Retry after reconnecting.`); }
  }, [scope, refresh]);

  useEffect(() => {
    let active = true;
    const probe = async () => {
      try {
        // A browser can report onLine=true during a real outage. This existing
        // public endpoint confirms reachability only; it never grants authority.
        const response = await fetch(`${apiBase}/health/`, { credentials: "omit", cache: "no-store", signal: AbortSignal.timeout(5000) });
        if (active) setOnline(response.ok);
      } catch { if (active) setOnline(false); }
    };
    const hint = () => { void probe(); void retry(); void relist().catch(() => undefined); };
    window.addEventListener("online", hint); window.addEventListener("offline", hint);
    // Reachability is established by fetch, never by the online hint alone.
    const timer = window.setInterval(hint, 15_000);
    const poll = scope ? window.setInterval(() => { void refresh().catch(() => undefined); }, 2000) : undefined;
    hint();
    return () => {
      active = false;
      window.removeEventListener("online", hint); window.removeEventListener("offline", hint);
      window.clearInterval(timer); window.clearInterval(poll);
    };
  }, [retry, refresh, relist, scope, apiBase]);

  const save = useCallback(async (session: KioskBootstrap, lease: KioskLease, work: KioskWorkPackage) => {
    const active = generation.current;
    try {
      const saved = await saveWorkPackage(token, API_V1_URL, session, lease, work);
      // The shift's scope may already hold its earlier unsynced handovers: drop it only if nothing is unsynced
      // (persona-fx-lending-r3 F1).
      if (generation.current !== active) { await wipeQueueIfSynced(saved.scope); return; }
      setQueue(saved); setStorageError(null);
      void relist().catch(() => undefined);
    } catch (error) {
      setStorageError(error instanceof Error ? error.message : t`Offline preparation failed. Continue online.`);
    }
  }, [token, relist]);

  // `confirmed` is the operator's explicit "discard" (persona-fx-lending-r2 F3): only then is unsynced work, in any
  // stored shift of this Station, deleted. Without it a lock or idle reset clears synced shifts and keeps the rest.
  const reset = useCallback(async (confirmed = false) => {
    generation.current += 1;
    if (typeof indexedDB === "undefined" || !navigator.locks) {
      if (queue) throw new Error(t`Offline storage cannot be cleared. Reconnect on this browser.`);
      setQueue(null); setRestored(false); return;
    }
    // Includes a scope not restored because multiple shifts existed. Other Stations are untouched.
    const states = await listQueues();
    for (const state of states.filter((item) => item.token === token)) {
      await (confirmed ? wipeQueue(state.scope) : wipeQueueIfSynced(state.scope));
    }
    setQueue(null); setRestored(false);
    await relist();
  }, [token, queue, relist]);

  // Explicit discard of one kept (expired) queue once staff recorded its handovers online.
  // `restored` drops too, so clearing it never ends the operator's fresh online shift.
  const discard = useCallback(async (target: string) => {
    generation.current += 1;
    await wipeQueue(target);
    setQueue(null); setRestored(false);
    await relist();
  }, [relist]);

  // Opens one kept (expired or stopped) queue for recording online. A kept queue grants no authority, so picking
  // one never resumes another person's shift.
  const select = useCallback((target: string) => {
    const picked = stored.find((item) => item.scope === target);
    if (picked && queueExpired(picked)) setQueue(picked);
  }, [stored]);

  // The selected queue as it is now, plus every other stored queue of this Station.
  const all = [...stored.filter((item) => item.scope !== queue?.scope), ...(queue ? [queue] : [])];
  const pendingOnDevice = all.reduce((sum, item) => sum + unsyncedCommands(item).length, 0);
  const keptQueues = all.filter((item) => queueExpired(item) && unsyncedCommands(item).length > 0);

  return { queue, setQueue, online, storageError, restored, save, refresh, retry, reset, discard, select,
    pendingOnDevice, keptQueues };
}
