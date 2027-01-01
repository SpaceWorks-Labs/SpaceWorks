import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";
import { Link, useInRouterContext } from "react-router-dom";

import { staffRequest } from "../../lib/api";
import { useStaffHref } from "./crossLinks/staffHref";

type Family = "members" | "events";
type MemberEmail = Partial<Record<Family, string | null>> & { can_change?: boolean };

/**
 * Decision 2448: where staff switch a member mail on (or send one), say that e-mail for that family is off and
 * link to the setting. The server says which settings page it is and who may change it, on the console's own
 * list of spaces, so one note answers every screen without a request of its own.
 */
export function MemberEmailOffNote({ makerspaceId, family }: { makerspaceId: number | undefined; family: Family }) {
  return makerspaceId ? <Note makerspaceId={makerspaceId} family={family} /> : null;
}

function Note({ makerspaceId, family }: { makerspaceId: number; family: Family }) {
  const spaces = useQuery({ queryKey: ["staff", "makerspaces"],
    queryFn: () => staffRequest<{ id: number; member_email?: MemberEmail }[]>("/admin/makerspaces"), enabled: false });
  const href = useStaffHref();
  // The switch may have moved since sign-in: ask again when the screen opens and the list is not fresh.
  const { dataUpdatedAt, refetch } = spaces;
  useEffect(() => {
    if (dataUpdatedAt && Date.now() - dataUpdatedAt > 30_000) void refetch();
  }, [makerspaceId]); // eslint-disable-line react-hooks/exhaustive-deps -- only when a screen opens
  const state = Array.isArray(spaces.data) ? spaces.data.find(row => row.id === makerspaceId)?.member_email : undefined;
  const section = state?.[family];
  if (!section) return null;
  return <p className="rounded-xl bg-warn-soft p-3 text-sm text-warn-ink" role="note">
    {family === "members"
      ? t`E-mail to members is switched off in this space, so people will not get this message by e-mail.`
      : t`E-mail about events is switched off in this space, so people will not get these messages by e-mail.`}
    {state?.can_change
      ? <>{" "}<SettingLink to={href("settings", {}, section)}>{t`Open the e-mail setting`}</SettingLink></>
      : <>{" "}{t`Someone who manages this space can switch it on.`}</>}
  </p>;
}

function SettingLink({ to, children }: { to: string; children: ReactNode }) {
  const className = "inline-flex min-h-11 items-center font-semibold underline underline-offset-4";
  return useInRouterContext() ? <Link className={className} to={to}>{children}</Link> : <a className={className} href={to}>{children}</a>;
}
