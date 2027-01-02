import type { ReactNode } from "react";

/** What a page passes to `MemberAuthPanel`. */
export type MemberAuthPanelProps = {
  /** Runs once the tokens are stored (the host loads who just signed in); the panel waits for it instead of flashing the form again. */
  onAuthenticated: () => void | Promise<void>;
  makerspaceSlug?: string;
  tenantBrand?: { name: string; logo?: string };
  /** true inside another page (an action card, a ticket panel): no logo, no brand panel, no h1. */
  embedded?: boolean;
  /** Page variant only: a line naming why sign-in is being asked for (e.g. an invitation). */
  eyebrow?: string;
  /** Heading for the sign-in mode where "Member sign in" would be wrong (the staff console). */
  loginTitle?: string;
  verifyExistingEmail?: boolean;
  /** Shown above the form, e.g. the reason for signing in or an error from the host page. */
  context?: ReactNode;
  /** Shown above the form instead of `context` while Create account is the open form. */
  signupContext?: ReactNode;
  /** Shown after the form, e.g. a way to back out of the host flow. */
  footer?: ReactNode;
  /** persona-fx-public F12: "Join" links open Create account (`?mode=signup`); spaces without self sign-up still get sign-in. */
  initialMode?: "login" | "signup";
};
