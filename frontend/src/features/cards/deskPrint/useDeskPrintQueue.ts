import { useCallback, useEffect, useRef, useState } from "react";

// The faces of the last few printed cards, kept in memory only (object URLs), so a card can be printed
// again with the network down. Nothing is persisted: closing the tab drops them and revokes the URLs.
const KEEP = 5;

export type QueuedPrint = { id: string; label: string; stockKey: string; widthMm: number; heightMm: number; faces: string[] };

export function useDeskPrintQueue() {
  const [queue, setQueue] = useState<QueuedPrint[]>([]);
  const queueRef = useRef<QueuedPrint[]>([]);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      queueRef.current.flatMap((entry) => entry.faces).forEach((url) => URL.revokeObjectURL(url));
      queueRef.current = [];
    };
  }, []);
  const remember = useCallback((entry: QueuedPrint) => {
    if (!active.current) {
      entry.faces.forEach((url) => URL.revokeObjectURL(url));
      return;
    }
    const current = queueRef.current;
    const next = [entry, ...current.filter((item) => item.id !== entry.id)].slice(0, KEEP);
    const retained = new Set(next.flatMap((item) => item.faces));
    current.flatMap((item) => item.faces).forEach((url) => {
      if (!retained.has(url)) URL.revokeObjectURL(url);
    });
    queueRef.current = next;
    setQueue(next);
  }, []);
  return { queue, remember };
}
