import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ActionControl } from "./ActionControl";
import type { EmptyProps } from "./types";
const Announce = createContext<((message: string) => void) | null>(null);
const Withdraw = createContext<((message: string) => void) | null>(null);

/**
 * One always-mounted polite region for everything below it: a message is heard because only the region's text changes.
 * A nested announcer defers to the outer one, except an `independent` one (a modal or drawer panel), whose region must sit
 * inside the `aria-modal` layer or some screen readers never read it.
 */
export function LiveAnnouncer({ children, independent = false }: { children: ReactNode; independent?: boolean }) {
  const outer = useContext(Announce);
  const parent = independent ? null : outer;
  const [message, setMessage] = useState("");
  const frame = useRef<number | null>(null);
  const pending = useRef<string[]>([]);
  const announce = useCallback((text: string) => {
    if (!pending.current.includes(text)) pending.current.push(text);
    if (frame.current !== null) return;
    setMessage("");
    frame.current = window.requestAnimationFrame(() => {
      frame.current = null;
      setMessage(pending.current.join(" "));
      pending.current = [];
    });
  }, []);
  // A message whose screen text is gone leaves the region, so browse mode never meets a stale copy. Emptying is silent.
  const withdraw = useCallback((text: string) => {
    pending.current = pending.current.filter(item => item !== text);
    setMessage(current => (current.includes(text) ? "" : current));
  }, []);
  useEffect(() => () => {
    if (frame.current !== null) window.cancelAnimationFrame(frame.current);
    frame.current = null;
    pending.current = [];
  }, []);
  if (parent) return <>{children}</>;
  return <Announce.Provider value={announce}><Withdraw.Provider value={withdraw}>{children}
    <span role="status" aria-atomic="true" className="sr-only" data-live-announcer="">{message}</span>
  </Withdraw.Provider></Announce.Provider>;
}

/** The nearest announcer's `announce`, or null when nothing above mounts one. */
export function useAnnouncer() {
  return useContext(Announce);
}

/** Takes a message back out of the nearest announcer's region once it is no longer on screen. */
export function useAnnouncementWithdraw() {
  return useContext(Withdraw);
}

export function useStatusAnnouncement(message: string | undefined) {
  const announce = useContext(Announce);
  useEffect(() => { if (message) announce?.(message); }, [announce, message]);
  return announce ? undefined : "status";
}

export type EmptyStateProps = EmptyProps | { title: string; description?: string; action?: ReactNode };
export function EmptyState(props: EmptyStateProps) {
  const modern = "message" in props;
  const status = useStatusAnnouncement(modern ? props.message : props.description ?? props.title);
  return <div className="flex min-h-32 flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line p-6 text-center">
    {modern ? <p role={status} className="max-w-md text-[15px] text-muted">{props.message}</p>
      : <><h3 className="title-section">{props.title}</h3>
        {props.description ? <p className="max-w-md text-sm text-muted">{props.description}</p> : null}</>}
    {modern ? props.action ? <ActionControl action={props.action} /> : null : props.action ? <div>{props.action}</div> : null}
  </div>;
}
