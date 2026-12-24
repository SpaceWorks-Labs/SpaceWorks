import { t } from "@lingui/core/macro";

import { featureEnabled } from "../../../lib/features";
import { GuestPassDesk } from "../../guestPasses/staff/GuestPassDesk";
import { MinorsDesk } from "./MinorsDesk";
import { VolunteerQueue } from "./VolunteerQueue";
import { LostFoundDesk } from "../lostFound/LostFoundDesk";
import { NoticeDesk } from "../notices/NoticeDesk";
import { PauseDesk } from "../pause/PauseDesk";
import { QuizDesk } from "../../forms/QuizDesk";

type Tab = { key: string; label: string; href: string };

/**
 * Decision 223 sections of the Members tab: Guests, Minors and Volunteering. Each exists only while
 * the membership module and its capability are on (#95/#218: off = no UI). The server gate for all
 * three is manage_members, the same as the Members tab itself.
 */
export function communityMemberTabs(features: string[], membershipEnabled: boolean): Tab[] {
  if (!membershipEnabled) return [];
  const tabs: [string, string, string][] = [
    ["guests", t`Guests`, "membership.guest_passes"],
    ["minors", t`Minors`, "membership.minors"],
    ["volunteering", t`Volunteering`, "membership.volunteer_credit"],
    ["notices", t`Notice board`, "notifications.notice_board"],
    ["pauses", t`Pauses`, "membership.freeze"],
    ["lostfound", t`Lost and found`, "membership.lost_found"],
    ["tests", t`Tests`, "membership.quizzes"],
  ];
  return tabs.filter(([, , key]) => featureEnabled(features, key)).map(([key, label]) => ({ key, label, href: `#${key}` }));
}

export function CommunityMemberTab({ tab, makerspaceId, features, canManageMakerspace, slug, currentUserId, minorId, onAllMinors }: {
  tab: string; makerspaceId: number; features: string[]; canManageMakerspace: boolean; slug?: string; currentUserId?: number;
  /** One minor record, opened from a notice; `onAllMinors` drops it from the address. */
  minorId?: number | null; onAllMinors?: () => void;
}) {
  if (tab === "guests") return <GuestPassDesk makerspaceId={makerspaceId} dayPassesOn={featureEnabled(features, "membership.day_passes")} />;
  if (tab === "minors") return <MinorsDesk key={minorId ?? "all"} makerspaceId={makerspaceId} canManageMakerspace={canManageMakerspace} only={minorId} onShowAll={onAllMinors} />;
  if (tab === "volunteering") return <VolunteerQueue makerspaceId={makerspaceId} currentUserId={currentUserId} />;
  if (tab === "notices") return <NoticeDesk makerspaceId={makerspaceId} publicHref={slug ? `/m/${slug}` : undefined} />;
  if (tab === "pauses") return <PauseDesk makerspaceId={makerspaceId} />;
  if (tab === "lostfound") return <LostFoundDesk makerspaceId={makerspaceId} />;
  if (tab === "tests") return <QuizDesk makerspaceId={makerspaceId} />;
  return null;
}
