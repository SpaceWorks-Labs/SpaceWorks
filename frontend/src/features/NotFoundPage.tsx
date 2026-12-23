import { t } from "@lingui/core/macro";
import { useLocation } from "react-router-dom";
import { CenteredCardLayout } from "../components/layouts";
import { useRef, useState } from "react";
import { NotFoundPatch } from "../components/delight/NotFoundPatch";
import { eggsAllowed, useDelight, useReducedMotion } from "../components/delight/DelightProvider";
import { PageMetadata } from "../components/PageMetadata";
import { LiveStatus } from "../components/ui/LiveStatus";

/** The one not-found page. Unknown routes and unpublished profiles render it identically. */
export function NotFoundPage() {
  const { pathname } = useLocation();
  const { enabled } = useDelight();
  const reduced = useReducedMotion();
  const [torn, setTorn] = useState(false);
  const dragStart = useRef<number | null>(null);
  const match = pathname.match(/^\/m\/([^/]+)/);
  const home = match ? `/m/${match[1]}` : "/";
  // Patch is the 404's one bold moment; kiosk, scanner and payment paths stay plain.
  const patch = enabled && eggsAllowed(pathname);
  return <><PageMetadata title={t`Page not found`} description={t`The link may be old, or the page moved.`} path={pathname} noindex />
  <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Compass", tone: "accent" }}
    eyebrow="404" title={t`We couldn't find that page`} body={t`The link may be old, or the page moved.`}
    content={enabled ? <div className="grid gap-4">
      {!torn ? <div className="rounded-2xl border border-dashed border-line bg-panel p-5"
        onPointerDown={event => { dragStart.current = event.clientY; }}
        onPointerUp={event => { if (dragStart.current !== null && Math.abs(event.clientY - dragStart.current) >= 40) setTorn(true); dragStart.current = null; }}
        onPointerCancel={() => { dragStart.current = null; }}>
        <dl className="grid gap-2 text-sm"><div><dt className="font-medium">{t`Item`}</dt><dd className="break-all">{pathname}</dd></div>
          <div><dt className="font-medium">{t`Status`}</dt><dd>{t`Not on the shelf`}</dd></div></dl>
      </div> : <div aria-hidden="true" className={`h-4 rounded-control border-t border-dashed border-line ${reduced ? "" : "sw-delight-pass"}`} />}
      <button type="button" className="desk-button" onClick={() => setTorn(true)} disabled={torn}>{t`Tear off the tag`}</button>
      <LiveStatus>{torn ? t`Tag removed. Return to the space to explore what’s available.` : t`Drag the tag or use the button to tear it off.`}</LiveStatus>
    </div> : undefined}
    primary={{ label: t`Back to home`, href: home }}
    escape={pathname.startsWith("/admin") ? { label: t`Staff sign-in`, href: "/admin" } : undefined} />
    {/* The spacer lets the card scroll clear of Patch's fixed strip on short screens. */}
    {patch ? <><div aria-hidden="true" className="h-28" /><NotFoundPatch /></> : null}</>;
}
