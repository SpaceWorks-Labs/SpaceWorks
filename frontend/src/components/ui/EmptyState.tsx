import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ActionControl } from "./ActionControl";
import type { EmptyProps } from "./types";

type Entry = { id: number; text: string };
/** `announce` returns the entry's id; `withdraw(id)` takes back only that entry. */
export type Announcer = { announce: (text: string) => number; withdraw: (id: number) => void };
const Announce = createContext<Announcer | null>(null);
let lastId = 0;

/**
 * One always-mounted polite region for everything below it (decision 2178). Each message is its own child node, added a
 * frame after it is asked for: an added node is read once, a repeated text is a new node, and a neighbour leaving never
 * wipes a message that is still on screen. A message that leaves the screen leaves the region (removal is silent), so
 * browse mode never meets a stale copy. A nested announcer defers to the outer one, except an `independent` one (a modal,
 * drawer or scanner panel), whose region must sit inside the `aria-modal` layer or some screen readers never read it.
 */
export function LiveAnnouncer({ children, independent = false }: { children: ReactNode; independent?: boolean }) {
  const outer = useContext(Announce);
  const [entries, setEntries] = useState<Entry[]>([]);
  const pending = useRef<Entry[]>([]);
  const frame = useRef<number | null>(null);
  const announcer = useMemo<Announcer>(() => ({
    announce(text) {
      const id = ++lastId;
      pending.current.push({ id, text });
      frame.current ??= window.requestAnimationFrame(() => {
        frame.current = null;
        const added = pending.current;
        pending.current = [];
        setEntries(list => [...list, ...added]);
      });
      return id;
    },
    withdraw(id) {
      pending.current = pending.current.filter(entry => entry.id !== id);
      setEntries(list => (list.some(entry => entry.id === id) ? list.filter(entry => entry.id !== id) : list));
    },
  }), []);
  useEffect(() => () => {
    if (frame.current !== null) window.cancelAnimationFrame(frame.current);
    frame.current = null;
    pending.current = [];
  }, []);
  if (outer && !independent) return <>{children}</>;
  return <Announce.Provider value={announcer}>{children}
    <span role="status" aria-atomic="false" className="sr-only" data-live-announcer="">
      {entries.map(entry => <span key={entry.id}>{entry.text} </span>)}
    </span>
  </Announce.Provider>;
}

/** The nearest announcer, or null when nothing above mounts one. */
export function useAnnouncer() {
  return useContext(Announce);
}

/**
 * Hands `read()` to the nearest announcer after every render in which it changed, and takes it back when it changes again
 * or the caller unmounts. Returns whether an announcer is above (without one the caller must be its own live region).
 */
export function useAnnouncedText(read: () => string) {
  const announcer = useContext(Announce);
  const said = useRef<{ text: string; id: number | null }>({ text: "", id: null });
  useEffect(() => {
    const text = read();
    if (text === said.current.text) return;
    if (said.current.id !== null) announcer?.withdraw(said.current.id);
    said.current = { text, id: text && announcer ? announcer.announce(text) : null };
  });
  useEffect(() => () => {
    if (said.current.id !== null) announcer?.withdraw(said.current.id);
    // Reset, or StrictMode's second effect pass sees the same text and never announces it again (aud-a11y-r2 F1).
    said.current = { text: "", id: null };
  }, [announcer]);
  return announcer !== null;
}

export function useStatusAnnouncement(message: string | undefined) {
  return useAnnouncedText(() => message ?? "") ? undefined : "status";
}

/** `mascot` is decoration above real words (a Woku pose); the words must work without it. */
export type EmptyStateProps = EmptyProps | { title: string; description?: string; action?: ReactNode; mascot?: ReactNode };
export function EmptyState(props: EmptyStateProps) {
  const modern = "message" in props;
  const status = useStatusAnnouncement(modern ? props.message : props.description ?? props.title);
  return <div className="flex min-h-32 flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line p-6 text-center">
    {props.mascot}
    {modern ? <p role={status} className="max-w-md text-[15px] text-muted">{props.message}</p>
      : <><h3 className="title-section">{props.title}</h3>
        {props.description ? <p className="max-w-md text-sm text-muted">{props.description}</p> : null}</>}
    {modern ? props.action ? <ActionControl action={props.action} /> : null : props.action ? <div>{props.action}</div> : null}
  </div>;
}
