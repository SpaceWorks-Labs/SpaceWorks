import { t } from "@lingui/core/macro";
import { useEffect, useRef, type ReactNode } from "react";

import { usePublicSignInConfig } from "../auth/usePublicSignInConfig";

export type AuthMode = "login" | "signup";

/**
 * persona-fx-public F1 / r2 F6: a signed-out visitor learns before acting that an account is needed. With self
 * sign-up closed it says so and offers only Sign in (no Create account button that leads nowhere). Shared by the
 * event registration form and the event ticket shop.
 */
export function AccountNotice({ action, onOpen }: { action: "register" | "order"; onOpen: (mode: AuthMode) => void }) {
  const { selfServeAccounts } = usePublicSignInConfig();
  const message = !selfServeAccounts ? t`You'll need an account here. Ask the staff to add you.`
    : action === "order" ? t`You'll need a free account to order tickets (about 2 minutes).` : t`You'll need a free account to register (about 2 minutes).`;
  return <div className="grid gap-2 rounded-lg border border-line bg-panel p-3 text-sm">
    <p>{message}</p>
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button min-h-11" onClick={() => onOpen("login")}>{t`Sign in`}</button>
      {selfServeAccounts ? <button type="button" className="desk-button min-h-11" onClick={() => onOpen("signup")}>{t`Create account`}</button> : null}
    </div>
  </div>;
}

/** The opened sign-in panel as a labelled section; it takes focus when the visitor opened it, since the pressed button is gone. */
export function AccountPanelSection({ focus, children }: { focus: boolean; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => { if (focus) ref.current?.focus(); }, [focus]);
  return <section ref={ref} tabIndex={-1} aria-label={t`Sign in or create an account`} className="focus-visible:outline-2 focus-visible:outline-focus">{children}</section>;
}
