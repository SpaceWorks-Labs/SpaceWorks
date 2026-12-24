import { t } from "@lingui/core/macro";
import { useRef, useState, type KeyboardEvent } from "react";
import { CollapsibleSection, Icon } from "../ui";
import { useLayoutMedia } from "./useLayoutMedia";

export type FlowStep = { key: string; label: string; state: "done" | "current" | "todo";
  summary?: string; required?: boolean; missing?: boolean };
export function FlowSteps({ steps, current, onStepSelect, headingLevel }: { steps: FlowStep[]; current: string; onStepSelect?: (key: string) => void; headingLevel?: 2 | 3 }) {
  const [open, setOpen] = useState(false);
  // The full rail only beside the work panel (xl two-column flow); a collapsed summary below that.
  const tablet = useLayoutMedia("(min-width: 1280px)");
  const navRef = useRef<HTMLElement>(null);
  const index = Math.max(0, steps.findIndex(step => step.key === current));
  const stepNumber = index + 1;
  const stepCount = steps.length;
  const stepLabel = steps[index]?.label ?? "";
  const summary = t`Step ${stepNumber} of ${stepCount} · ${stepLabel}`;
  const moveFocus = (event: KeyboardEvent) => {
    if (!["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const buttons = Array.from(navRef.current?.querySelectorAll("button") ?? []);
    if (!buttons.length) return;
    const focused = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
      : (focused + (event.key === "ArrowUp" || event.key === "ArrowLeft" ? -1 : 1) + buttons.length) % buttons.length;
    event.preventDefault(); buttons[next]?.focus();
  };
  const rail = <nav ref={navRef} aria-label={t`Flow steps`} onKeyDown={moveFocus}>
    <ol className="grid gap-3 md:flex md:flex-wrap xl:grid">{steps.map((step, i) => <li key={step.key}
      aria-current={step.key === current ? "step" : undefined} className="min-w-0">
      <div className={`flex min-h-11 items-start gap-3 rounded-control border p-3 ${step.key === current ? "border-accent bg-accent-soft text-accent-ink" : "border-line text-ink"}`}>
        <span aria-hidden="true">{step.state === "done" ? <Icon name="Check" /> : i + 1}</span>
        <div className="min-w-0 flex-1">
          {step.state === "done" && onStepSelect ? <button type="button" className="desk-button-ghost w-full justify-start text-left"
            onClick={() => onStepSelect(step.key)}>{step.label}</button> : <p className="font-semibold">{step.label}</p>}
          <p className="text-sm">{step.state === "done" ? t`Completed` : step.key === current ? t`Current step` : t`Not started`}</p>{step.required ? <p className="text-sm">{t`Required`}</p> : null}
          {step.summary ? <p className="mt-1 break-words text-sm">{step.summary}</p> : null}
          {step.missing ? <p className="mt-1 text-sm text-danger">{t`Required information missing`}</p> : null}
        </div>
      </div>
    </li>)}</ol>
  </nav>;
  if (steps.length <= 1) return null;
  return tablet ? rail : <CollapsibleSection headingLevel={headingLevel} title={summary} open={open} onToggle={() => setOpen(!open)}>{rail}</CollapsibleSection>;
}
