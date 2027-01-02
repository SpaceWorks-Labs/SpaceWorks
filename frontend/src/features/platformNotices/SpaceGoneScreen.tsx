import { t } from "@lingui/core/macro";
import { CenteredCardLayout } from "../../components/layouts";

/** The public availability answer (decision 1100: `archived` and `moved` alongside `paused`, built by DEFECTS-UXD). */
export type SpaceAvailability = { state: "active" | "paused" | "archived" | "moved" };

/**
 * UX-D (decision 1100): what a public page of a closed (archived) or moved (tenant-migrated) space shows, instead
 * of the generic not-found. It says what happened in member words and offers the way on; it reveals nothing else
 * about the space. The move records no web address, so a moved space's visitors are told to ask the space (decision 2279).
 */
export function SpaceGoneScreen({ state }: { state: "archived" | "moved" }) {
  if (state === "moved") {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ArrowUpRight", tone: "info" }} title={t`This space has moved`}
      body={<><p>{t`This space now runs on another server, so its pages are no longer here.`}</p>
        <p className="mt-2">{t`Contact the space for its new address.`}</p></>}
      primary={{ label: t`Find another space`, href: "/" }} />;
  }
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Lock", tone: "neutral" }} title={t`This space has closed`}
    body={<><p>{t`This space is no longer open on SpaceWorks, so its pages, bookings and borrowing are closed.`}</p>
      <p className="mt-2">{t`If you owe or are owed anything, the space can still settle it with you directly.`}</p></>}
    primary={{ label: t`Find another space`, href: "/" }} />;
}
