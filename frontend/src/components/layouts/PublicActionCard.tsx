import { useStatusAnnouncement } from "../ui/EmptyState";
import { t } from "@lingui/core/macro";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ActionControl, Card, Modal } from "../ui";
import type { Action } from "../ui";
import { useLayoutMedia } from "./useLayoutMedia";

export type PublicActionCardProps = {
  title: string;
  summary?: ReactNode;
  form?: ReactNode;
  primary?: Action;
  secondary?: Action[];
  note?: string;
  state: "open" | "closed" | "done";
  doneContent?: ReactNode;
  /** onOpen runs before the sheet opens; secondary adds a second verb that opens the same sheet. */
  mobileBar?: { summary: string; label: string; initiallyOpen?: boolean; onOpen?: () => void; secondary?: { label: string; onOpen: () => void } };
};
function ActionCardContent({ title, summary, form, primary, secondary, note, state, doneContent, inSheet = false }: PublicActionCardProps & { inSheet?: boolean }) {
  const message = state === "done" ? (typeof doneContent === "string" ? doneContent : t`Complete`)
    : state === "closed" ? note ?? t`This action is closed.` : undefined;
  const status = useStatusAnnouncement(message);
  return <Card className="grid gap-4 shadow-overlay">
    {/* The phone sheet already titles itself; repeating it reads as a duplicate heading. */}
    {inSheet ? null : <h2 className="title-panel">{title}</h2>}{summary}
    <div role={status} className="empty:sr-only">{state === "done" ? doneContent ?? message : message}</div>
    {state === "open" ? <>{form}{primary ? <ActionControl action={primary} primary className="desk-button-brand w-full" /> : null}</> : null}
    {secondary?.length ? <div className="flex flex-wrap gap-2">{secondary.map(action => <ActionControl key={action.label} action={action} />)}</div> : null}
    {note && state !== "closed" ? <p className="text-sm text-muted">{note}</p> : null}
  </Card>;
}
/** One form tree: inline at tablet/desktop (beside the content when it keeps 360px, else under it), a sheet on phones. */
export function PublicActionCard(props: PublicActionCardProps) {
  const [open, setOpen] = useState(props.mobileBar?.initiallyOpen ?? false);
  const tablet = useLayoutMedia("(min-width: 768px)");
  const bar = useRef<HTMLDivElement>(null);
  const showBar = !tablet && Boolean(props.mobileBar);
  useLayoutEffect(() => {
    const element = bar.current;
    if (!showBar || !element) return;
    const property = "--public-mobile-action-height";
    const page = document.documentElement;
    const measure = () => page.style.setProperty(property, `${element.getBoundingClientRect().height}px`);
    measure();
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(measure);
    observer?.observe(element, { box: "border-box" });
    window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      page.style.removeProperty(property);
    };
  }, [showBar]);
  if (tablet || !props.mobileBar) return <aside aria-label={props.title} className="min-w-0 self-start xl:sticky xl:top-6 xl:max-h-[calc(100dvh-3rem)] xl:overflow-y-auto xl:overscroll-contain"><ActionCardContent {...props} /></aside>;
  const mobileBar = props.mobileBar;
  return <>
    <div ref={bar} className="sw-public-mobile-bar sw-fixed-bottom-bar flex flex-wrap items-center justify-between gap-3 border-t border-line bg-panel">
      <p className="min-w-0 flex-1 basis-40 text-sm text-ink">{mobileBar.summary}</p>
      <div className="flex flex-wrap gap-2">
        {mobileBar.secondary ? <ActionControl action={{ label: mobileBar.secondary.label, onClick: () => { mobileBar.secondary?.onOpen(); setOpen(true); } }} /> : null}
        <ActionControl primary className="desk-button-brand" action={{ label: mobileBar.label, onClick: () => { mobileBar.onOpen?.(); setOpen(true); } }} />
      </div>
    </div>
    <Modal open={open} onClose={() => setOpen(false)} title={props.title}
      footer={<ActionControl action={{ label: t`Close`, onClick: () => setOpen(false) }} />}>
      <ActionCardContent {...props} inSheet />
    </Modal>
  </>;
}
