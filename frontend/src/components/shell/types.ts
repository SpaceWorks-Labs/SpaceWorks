import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import type { Action, Identity } from "../ui";
import type { LocaleCode } from "../../generated/locales";

export type ShellItem = { key: string; label: string; href: string; icon: LucideIcon;
  badge?: number; badgeLabel?: string; children?: ShellItem[]; onSelect?: () => void };
export type ShellSection = { key: string; label?: string; caption?: string; items: ShellItem[]; more?: ShellItem[] };
export type ShellWorkspace = { name: string; subtitle: string; avatar: Identity; menu?: Action[]; locked?: boolean };
export type ShellUser = { id?: string | number; name: string; role?: string; /** The person's own profile photo URL; initials show without it. */ avatarUrl?: string | null; menu: Action[]; /** Omitted for a signed-out visitor: no Sign out entry. */ onSignOut?: () => void;
  /** Saves a language choice to the signed-in account, so emails and other devices follow it. */ saveLanguage?: (code: LocaleCode | null) => Promise<unknown> };
export type AppShellProps = {
  variant: "staff" | "member"; workspace?: ShellWorkspace;
  search?: { label: string; shortcut: "mod+k"; onOpen: () => void };
  nav: ShellSection[]; activeKey: string; footerLinks?: Action[]; user: ShellUser;
  compactNav: "drawer" | "bottom-tabs"; status?: ReactNode; children: ReactNode;
  /** Phone bottom bar destinations picked by the caller (always followed by "More"); default: the first nav items. */
  bottomNav?: ShellItem[];
};
export const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
