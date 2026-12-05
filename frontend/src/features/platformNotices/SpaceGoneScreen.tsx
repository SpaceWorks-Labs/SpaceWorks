import { t } from "@lingui/core/macro";
import { CenteredCardLayout } from "../../components/layouts";

/** The public availability answer (decision 1100: `archived` and `moved` alongside `paused`, built by DEFECTS-UXD). */
export type SpaceAvailability = { state: "active" | "paused" | "archived" | "moved"; moved_to?: string | null };

/** Only an absolute https address (or a same-site path) is ever offered as a link to where a space went. */
export function safeMovedTo(value?: string | null): string {
  if (!value) return "";
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  try { const url = new URL(value); return url.protocol === "https:" && !url.username && !url.password ? url.href : ""; }
  catch { return ""; }
}

/**
 * UX-D (decision 1100): what a public page of a closed (archived) or moved (tenant-migrated) space shows, instead
 * of the generic not-found. It says what happened in member words and offers the way on; it reveals nothing else
 * about the space.
 */
export function SpaceGoneScreen({ state, movedTo }: { state: "archived" | "moved"; movedTo?: string | null }) {
  const next = safeMovedTo(movedTo);
  if (state === "moved") {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ArrowUpRight", tone: "info" }} title={t`This space has moved`}
      body={<><p>{t`This space now runs on another server, so its pages are no longer here.`}</p>
        <p className="mt-2">{next ? t`Your account, bookings and loans moved with it. Sign in there with the same details.` : t`Contact the space for its new address.`}</p></>}
      primary={next ? { label: t`Go to its new address`, href: next } : { label: t`Find another space`, href: "/" }}
      escape={next ? { label: t`Find another space`, href: "/" } : undefined} />;
  }
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Lock", tone: "neutral" }} title={t`This space has closed`}
    body={<><p>{t`This space is no longer open on SpaceWorks, so its pages, bookings and borrowing are closed.`}</p>
      <p className="mt-2">{t`If you owe or are owed anything, the space can still settle it with you directly.`}</p></>}
    primary={{ label: t`Find another space`, href: "/" }} />;
}
