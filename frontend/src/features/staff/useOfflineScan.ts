import { useCallback, useRef, useState } from "react";
import type { DeskBadge, DeskBundle } from "./eventBadges/deskBadgeApi";
import type { ScannedGuest } from "./eventCheckInOfflineApi";

/** Offline check-in: the open scanner, the guest who was scanned and waits for Confirm, and the badge being printed. */
export function useOfflineScan() {
  const [resolved, setResolved] = useState<ScannedGuest | null>(null);
  const [scanning, setScanning] = useState(false);
  const [missed, setMissed] = useState(false);
  const [printing, setPrinting] = useState<{ badge: DeskBadge; bundle: DeskBundle } | null>(null);
  /** The guest on the card right now, also for a tap or an answer that comes before the next render. */
  const card = useRef<ScannedGuest | null>(null);
  const confirming = useRef(false);
  /** Counts confirmations and ends of the list, so that a badge that arrives late is not shown any more. */
  const turn = useRef(0);
  const show = useCallback((guest: ScannedGuest | null) => { card.current = guest; setResolved(guest); }, []);
  /** The list can no longer be used: a guest scanned but not confirmed was not checked in, and staff must know it. */
  const endScan = useCallback(() => {
    turn.current += 1;
    setPrinting(null); setScanning(false);
    if (confirming.current) return; // the save under way decides whether the guest is checked in
    if (card.current) setMissed(true);
    show(null);
  }, [show]);
  return { resolved, show, scanning, setScanning, missed, setMissed, printing, setPrinting, card, confirming, turn, endScan };
}
