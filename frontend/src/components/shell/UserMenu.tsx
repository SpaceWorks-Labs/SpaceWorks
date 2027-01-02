import { t } from "@lingui/core/macro";
import { ChevronDown } from "lucide-react";
import { useEffect, useEffectEvent } from "react";
import { ActionControl, Avatar } from "../ui";
import { ThemeToggle } from "../ThemeToggle";
import { Disclosure } from "./Disclosure";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { tellUnsavedLanguage } from "./languageSave";
import type { ShellUser } from "./types";

export function UserMenu({ user, above = true, compact = false }: { user: ShellUser; above?: boolean; compact?: boolean }) {
  const { saveLanguage } = user;
  const canSave = Boolean(saveLanguage);
  const tellUnsaved = useEffectEvent(() => { if (saveLanguage) tellUnsavedLanguage(saveLanguage); });
  // Only when the menu first appears, so a notice kept just before the reload is told after it.
  useEffect(() => { if (canSave) tellUnsaved(); }, [canSave]);
  return <Disclosure above={above} label={<><span aria-hidden="true"><Avatar name={user.name} size="sm" src={user.avatarUrl} /></span>
    <span className={compact ? "sr-only" : "min-w-0 flex-1"}><span className="block break-words text-sm font-semibold">{user.name}</span>{" "}
      {user.role ? <span className="block break-words text-xs text-muted">{user.role}</span> : null}</span>{compact ? null : <ChevronDown aria-hidden="true" size={24} />}</>}>
    {user.menu.map(action => <ActionControl key={action.label} action={action} className="w-full justify-start" />)}
    <div className="py-2"><ThemeToggle /></div>
    <div className="py-2"><LanguageSwitcher variant="select" onPersist={user.saveLanguage} /></div>
    {user.onSignOut ? <button type="button" className="desk-button-ghost w-full justify-start" onClick={user.onSignOut}>{t`Sign out`}</button> : null}
  </Disclosure>;
}
