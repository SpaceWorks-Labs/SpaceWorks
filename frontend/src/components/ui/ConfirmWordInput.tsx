import type { InputHTMLAttributes } from "react";

/** The field in which a name or word is typed only to confirm an action. It is no work to lose, so a dialog that is left with
 *  a half-typed word closes without "Discard changes?" (leave-guard-r3 F4). */
export function ConfirmWordInput({ className = "desk-input", ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input autoComplete="off" autoCapitalize="none" spellCheck={false} {...props} className={className} data-unwatched="" />;
}
