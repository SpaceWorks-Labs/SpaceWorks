import { t } from "@lingui/core/macro";
import type { DeletionBlocker } from "./accountDeletionApi";

const destinations = (): Record<string, [string, string]> => ({
  unpaid_charges: ["payments", t`View charges`], refund_in_progress: ["payments", t`View refunds`],
  refund_under_review: ["payments", t`View refunds`],
  deposit_held: ["payments", t`View deposits`], active_loans: ["loans", t`View borrowed hardware`],
  open_requests: ["loans", t`View hardware requests`], problem_report_open: ["loans", t`View problem reports`],
  upcoming_bookings: ["bookings", t`Manage bookings`], upcoming_registrations: ["events", t`Manage registrations`],
  open_service_jobs: ["overview", t`View machine jobs`], access_restricted: ["overview", t`Contact makerspace staff`],
  last_manager: ["account?section=membership", t`Manage makerspace staff`],
  makerspace_gated: ["overview", t`View makerspace status`],
});

const stillPayable = new Set(["unpaid_charges", "refund_in_progress"]);

export function AccountDeletionBlockers({ blockers, slug }: { blockers: DeletionBlocker[]; slug: string }) {
  return <ul className="grid gap-3">{blockers.map((row, index) => {
    const [screen, label] = destinations()[row.code] || ["account-portal", t`View account`];
    // Global preview returns IDs across spaces; each action must lead to that
    // space, never silently send another tenant's blocker to the current space.
    const targetSlug = row.makerspace_slug || slug;
    const base = row.makerspace_member_url || (targetSlug ? `/m/${encodeURIComponent(targetSlug)}/member` : "/member");
    const href = row.organization_id ? row.organization_url || "/admin/organizations"
      : row.code === "last_manager" ? base.replace(/\/member\/?$/, "/admin/members")
      : `${base}/${screen}`;
    // A paused space shows nothing at all. A closed one has no pages of its own; only its charges can still be read and paid.
    const link = row.makerspace_paused ? null : row.makerspace_closed
      ? stillPayable.has(row.code) ? { href: "/member/archived", label } : null
      // Made without signing in, so the person's own loans page does not list it.
      : row.code === "active_loans_without_account"
        ? { href: `${base.replace(/\/member\/?$/, "")}/#contact`, label: t`Contact the space` }
        : { href, label: row.organization_id ? t`Manage organization governors` : label };
    return <li key={`${row.code}-${row.makerspace_id}-${index}`} className="rounded-xl border border-line p-3">
      <p>{row.detail}{row.count > 1 ? ` (${row.count})` : ""}</p>
      {row.makerspace_name ? <p className="text-sm text-muted">{row.makerspace_name}</p> : null}
      {link ? <a className="desk-button mt-2 inline-flex" href={link.href}>{link.label}</a> : null}
    </li>;
  })}</ul>;
}
