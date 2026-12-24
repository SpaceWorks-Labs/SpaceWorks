import { ph, t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { X } from "lucide-react";
import { Icon } from "../../components/ui";
import { toneSurfaceClasses } from "../../components/ui/tones";
import type { Tone } from "../../components/ui";
import { spaceNotice, useDismissedAnnouncements, type NoticeAnnouncement, type PlatformNotices } from "./platformNoticesApi";

const TONES: Record<NoticeAnnouncement["severity"], Tone> = { info: "info", maintenance: "warn", policy: "info", warning: "warn" };
const LEADS = (): Record<NoticeAnnouncement["severity"], string> => ({ info: t`Announcement`, maintenance: t`Planned maintenance`, policy: t`Policy change`, warning: t`Important` });

function Banner({ tone, children, onDismiss, dismissLabel }: { tone: Tone; children: ReactNode; onDismiss?: () => void; dismissLabel?: string }) {
  return <div className={`flex min-w-0 items-start gap-3 rounded-xl border p-4 ${toneSurfaceClasses[tone]}`}>
    <Icon name={tone === "warn" ? "TriangleAlert" : "Info"} />
    <div className="min-w-0 flex-1 text-sm [overflow-wrap:anywhere]">{children}</div>
    {onDismiss ? <button type="button" aria-label={dismissLabel} onClick={onDismiss}
      className="-m-2 inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
      <X aria-hidden="true" size={18} /></button> : null}
  </div>;
}

export type NoticeSurface = "staff" | "member";

/**
 * Announcements that apply here. The server already limits both id lists to the VIEWER's own spaces.
 * Staff screens: those reaching this space (an empty list is the superadmin's "every space").
 * Member screens: only those that reach the viewer as a member, of this space when one is shown.
 */
export function applicableAnnouncements(data: PlatformNotices | undefined, spaceId?: number, surface: NoticeSurface = "staff") {
  return (data?.announcements ?? []).filter(row => {
    if (surface === "member") {
      const ids = row.member_makerspace_ids ?? [];
      return ids.length > 0 && (spaceId === undefined || ids.includes(spaceId));
    }
    return spaceId === undefined || !row.makerspace_ids.length || row.makerspace_ids.includes(spaceId);
  });
}

/**
 * The platform banners above a signed-in screen: live announcements (dismissible, remembered per browser)
 * and, when this space is read-only, why nothing new can be created. Paused spaces never reach here:
 * their shells render the paused page instead.
 */
export function PlatformNoticeBanners({ data, space, surface = "staff" }: {
  data: PlatformNotices | undefined; space?: { id?: number; slug?: string }; surface?: NoticeSurface;
}) {
  const { ids, dismiss } = useDismissedAnnouncements();
  const readOnly = space ? spaceNotice(data, space) : undefined;
  // A screen for one space whose id is still loading shows no announcements yet, rather than every space's (#195).
  const spaceId = space?.id ?? (space?.slug ? data?.spaces?.find(row => row.slug === space.slug)?.id : undefined);
  const spacePending = space !== undefined && spaceId === undefined;
  const announcements = spacePending ? [] : applicableAnnouncements(data, spaceId, surface).filter(row => !ids.includes(row.id));
  const alerts = surface === "staff" ? data?.operator_alerts : undefined;
  const problems = [
    alerts?.backup === "overdue" ? t`No backup has succeeded within its expected time. Check the backup settings and the scheduler.` : null,
    alerts?.backup === "off" ? t`Automatic backups are off.` : null,
    alerts?.scheduler === "silent" ? t`Scheduled jobs have shown no sign of life. Backups, reminders and other background work are not running.` : null,
  ].filter(Boolean);
  if (!announcements.length && readOnly?.state !== "read_only" && !problems.length) return null;
  return <div className="mb-4 grid gap-3" aria-label={t`Platform notices`} role="region">
    {problems.map(text => <Banner key={text} tone="warn"><p><strong>{text}</strong></p></Banner>)}
    {readOnly?.state === "read_only" ? <Banner tone="warn">
      <p><strong>{t`This space is read-only: you can view and export, but nothing new can be created.`}</strong>{readOnly.reason ? <> {readOnly.reason}</> : null}</p>
    </Banner> : null}
    {announcements.map(row => <Banner key={row.id} tone={TONES[row.severity] ?? "info"} onDismiss={() => dismiss(row.id)} dismissLabel={t`Dismiss announcement: ${ph({ title: row.title })}`}>
      <p className="text-xs font-semibold">{LEADS()[row.severity] ?? t`Announcement`}</p>
      <p><strong>{row.title}</strong></p>
      <p className="mt-1 whitespace-pre-line">{row.body}</p>
    </Banner>)}
  </div>;
}
