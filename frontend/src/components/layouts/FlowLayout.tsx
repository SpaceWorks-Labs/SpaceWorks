import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ActionControl, Callout, Card, ConfirmDialog, Modal, PageHeader } from "../ui";
import type { Action, CalloutProps } from "../ui";
import { ResultPanel, type ResultPanelProps } from "../ui/ResultPanel";
import { FlowSteps, type FlowStep } from "./FlowSteps";
import { LayoutFrame, QueryContent } from "./LayoutFrame";
import type { LayoutProps } from "./types";
import { agreeToLeave, useUnsavedWork } from "../../lib/unsavedWork";

type Presentation = { presentation?: "page" | "kiosk"; open?: never } | { presentation: "dialog"; open: boolean };
export type FlowLayoutProps = LayoutProps & Presentation & {
  title: string;
  subject?: string;
  steps: FlowStep[];
  current: string;
  onStepSelect?: (key: string) => void;
  work: ReactNode;
  footer: { back?: Action; next: Action };
  onCancel: () => void;
  /** Set it while there is unsaved work. Cancel asks with this text; leaving the page in any other way asks too. */
  leaveGuard?: string;
  result?: ResultPanelProps;
  error?: CalloutProps;
  compact?: boolean;
  pending?: boolean;
  /** Set the title in the Unbounded accent: the layout's one accent. */
  accentTitle?: boolean;
};
export function FlowLayout({ title, subject, steps, current, onStepSelect, work, footer, onCancel, leaveGuard,
  result, error, compact, pending, accentTitle = false, presentation = "page", open, standalone = presentation === "page", width, ...query }: FlowLayoutProps) {
  const [confirmLeave, setConfirmLeave] = useState(false);
  // A shared station never holds a page for one person's work.
  useUnsavedWork(Boolean(leaveGuard) && !result && presentation !== "kiosk" && open !== false);
  const workRef = useRef<HTMLDivElement>(null);
  const previous = useRef(current);
  useEffect(() => {
    if (previous.current !== current) { workRef.current?.focus(); previous.current = current; }
  }, [current]);
  const busy = Boolean(pending || footer.next.pending || footer.back?.pending);
  const cancel = () => { if (!busy) { if (leaveGuard && !result) setConfirmLeave(true); else onCancel(); } };
  const blocked = query.state.status !== "ready" || query.isEmpty;
  const next = { ...footer.next, disabled: footer.next.disabled || blocked,
    disabledReason: blocked ? t`Wait until this step is ready.` : footer.next.disabledReason ?? (footer.next.disabled ? t`Complete this step before continuing.` : undefined) };
  const content = <LayoutFrame standalone={presentation === "page" && standalone} width={width}
    className={presentation === "kiosk" ? "sw-kiosk-flow sw-overlay-content" : presentation === "dialog" ? "sw-overlay-content" : ""}>
    {presentation === "kiosk" ? <div className="mb-6"><h2 className={`title-panel${accentTitle ? " font-accent" : ""}`}>{title}</h2>
      {subject ? <p className="mt-2 text-muted">{subject}</p> : null}</div>
      : presentation === "dialog" ? subject ? <p className="mb-6 text-base text-muted">{subject}</p> : null
      : <PageHeader title={title} subtitle={subject} accentTitle={accentTitle} />}
    <div className={steps.length > 1 && !compact && !result ? "sw-flow-columns" : "grid min-w-0 gap-6"}>
      {!result ? <FlowSteps steps={steps} current={current} onStepSelect={onStepSelect} headingLevel={presentation === "page" ? 2 : 3} /> : null}
      <div ref={workRef} role="group" tabIndex={-1} aria-label={steps.find(step => step.key === current)?.label ?? t`Work panel`}
        className="min-w-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
        <QueryContent {...query}><Card>{result ? <ResultPanel {...result} /> : work}</Card></QueryContent>
        {error ? <div className="mt-4" role="alert"><Callout {...error} /></div> : null}
        <div className="sw-sticky-footer mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line bg-panel pt-4">
          <ActionControl action={{ label: result ? t`Done` : t`Cancel`, onClick: cancel, disabled: busy }} />
          {!result ? <div className="ml-auto flex flex-wrap items-center justify-end gap-3">
            {footer.back ? <ActionControl action={footer.back} /> : null}<ActionControl primary action={next} />
          </div> : null}
        </div>
      </div>
    </div>
  </LayoutFrame>;
  return <>
    {presentation === "dialog" ? <Modal open={Boolean(open)} guardTyping={!leaveGuard} onClose={cancel} title={title} accentTitle={accentTitle} size="xl">{content}</Modal> : content}
    <ConfirmDialog open={confirmLeave} title={t`Leave this task?`} message={leaveGuard ?? t`Leave this task?`}
      confirmLabel={t`Leave task`} cancelLabel={t`Keep working`} onCancel={() => { if (!busy) setConfirmLeave(false); }}
      pending={busy} onConfirm={() => { if (!busy) { setConfirmLeave(false); agreeToLeave(); onCancel(); } }} />
  </>;
}
