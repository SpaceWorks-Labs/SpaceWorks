import { t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { ConfirmDialog } from "./ConfirmDialog";
import { RouteLink } from "./RouteLink";
import { BoxArt } from "../BoxSpinner";
import { Icon } from "./icon";
import type { Action } from "./types";
export type ActionControlProps = { action: Action; primary?: boolean; className?: string; submit?: boolean };
/** Shared action slots keep pending, disabled reasons and confirmation copy consistent. */
export function ActionControl({ action, primary = false, className = "", submit = false }: ActionControlProps) {
  const reasonId = useId();
  const [confirming, setConfirming] = useState(false);
  const run = () => { if (action.confirm) setConfirming(true); else action.onClick?.(); };
  const blocked = Boolean(action.disabled || action.pending);
  // A reason explains a disabled action; while pending the control is busy, not blocked for that reason.
  const reason = action.disabled && !action.pending ? action.disabledReason : undefined;
  const label = action.pending ? action.pendingLabel ?? t`Working…` : action.confirms && !action.label.endsWith("…")
    ? `${action.label}…` : action.label;
  const style = action.tone === "danger" ? "desk-button-danger-outline"
    : primary ? "desk-button-primary" : "desk-button";
  const classes = `${style} min-w-11 gap-2 ${className}`;
  const content = <>{action.pending ? <BoxArt size={16} mono /> : action.icon ? <Icon name={action.icon} /> : null}{label}</>;
  return <>
    {action.href ? <RouteLink href={blocked ? undefined : action.href} role={blocked ? "link" : undefined}
      title={reason} aria-disabled={blocked || undefined} aria-busy={action.pending || undefined}
      aria-describedby={reason ? reasonId : undefined} tabIndex={blocked ? (reason ? 0 : -1) : undefined}
      target={action.external ? "_blank" : undefined} rel={action.external ? "noopener noreferrer" : undefined}
      className={`${classes} ${blocked ? "cursor-not-allowed border-line bg-surface text-muted" : ""}`}
      onClick={event => { if (blocked) event.preventDefault(); else run(); }}>{content}</RouteLink>
      : <button type={submit ? "submit" : "button"} className={`${classes} ${blocked ? "cursor-not-allowed !border-line !bg-surface !text-muted" : ""}`}
        disabled={blocked && !reason} aria-disabled={blocked || undefined} aria-busy={action.pending || undefined}
        aria-describedby={reason ? reasonId : undefined} onClick={event => {
          if (blocked) { event.preventDefault(); return; }
          if (!submit) run();
          else if (action.confirm) {
            event.preventDefault();
            if (event.currentTarget.form?.reportValidity()) run();
          }
        }}>{content}</button>}
    {reason ? <span id={reasonId} className="self-center text-sm text-muted">{reason}</span> : null}
    {confirming && action.confirm ? <ConfirmDialog open title={action.confirm.title} message={action.confirm.message}
      confirmLabel={action.confirm.confirmLabel ?? action.label} tone={action.tone === "danger" ? "danger" : "default"}
      onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); action.onClick?.(); }} /> : null}
  </>;
}
