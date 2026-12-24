import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";
import { Callout } from "../../../components/ui";
import { formatNumber } from "../../../lib/format";
import { roleLabel, type MergePreview, type MergeResult, type RoleGrant } from "./accountLinkApi";


/** The server names a conflict by its table; a member needs to know what kind of record it is (screens-05 F26). */
function conflictLabel(model: string) {
  switch (model.split(".")[0].toLowerCase()) {
    case "makerspaces": case "memberships": return t`Membership details`;
    case "events": case "event_reimbursements": return t`Event records`;
    case "bookings": return t`Booking records`;
    case "machines": return t`Machine training and access`;
    case "payments": return t`Payment records`;
    case "hardware_requests": case "inventory": return t`Borrowing records`;
    case "notifications": case "notify": return t`Message choices`;
    default: return t`Profile detail`;
  }
}
/** One line per kind of record and outcome, however many tables are behind it. */
const conflictKinds = (conflicts: MergePreview["conflicts"]) => [...new Map(conflicts.map(row => {
  const item = { label: conflictLabel(row.model), kept: Boolean(row.kept_on_shell) };
  return [`${item.label}:${item.kept}`, item] as const;
})).values()];

function Grants({ grants, empty }: { grants: RoleGrant[]; empty: string }) {
  if (!grants.length) return <p className="text-sm text-muted">{empty}</p>;
  return <ul className="grid gap-2">{grants.map(grant => <li key={grant.makerspace.id} className="rounded-control border border-line p-3">
    <p className="font-semibold text-ink">{grant.makerspace.name}</p>
    <p className="text-sm text-muted">{grant.roles.map(roleLabel).join(", ") || t`No roles`}</p>
  </li>)}</ul>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className="grid gap-2"><h3 className="title-section">{title}</h3>{children}</section>;
}

const Counts = ({ rows }: { rows: [string, number][] }) => <dl className="grid gap-2 sm:grid-cols-2">{rows.map(([label, value]) =>
  <div key={label} className="rounded-control border border-line p-3"><dt className="text-sm text-muted">{label}</dt>
    <dd className="text-lg font-semibold tabular-nums text-ink">{value}</dd></div>)}</dl>;

export const GraceCallout = () => <Callout size="panel" tone="warn" lead={t`Two-step sign-in needed.`} body={t`You'll get staff roles without two-step sign-in. You have 3 days to set it up before staff screens are blocked; member features keep working.`}
  action={{ label: t`Set up two-step sign-in now`, href: "/mfa" }} />;

/** What the link would do, exactly as the server computed it; the confirm sends this preview's hash back. */
export function ReviewStep({ preview }: { preview: MergePreview }) {
  const { source, privilege_diff: diff, moves, conflicts } = preview;
  const charges = preview.pending_charge_cancellations ?? [];
  return <div className="grid gap-6">
    <p className="text-sm text-muted">{t`Linking `}<strong className="text-ink">{source.display_name || source.username}</strong>
      {source.display_name && source.username ? <> (@{source.username})</> : null} {t` into this account. Nothing has changed yet.`}</p>
    {preview.grace_opens ? <GraceCallout /> : null}
    <Section title={t`Staff roles you gain`}><Grants grants={diff.roles_gained} empty={t`No new staff roles.`} /></Section>
    {diff.authority_withheld ? <Section title={t`Staff access that will end`}>
      <p className="text-sm text-muted">{t`The other account has two-step sign-in, so emailed codes can't move its staff roles, grants or API clients. To keep them, go back and use its password with its authenticator or passkey.`}</p>
      <Grants grants={diff.roles_withheld ?? []} empty="" /></Section> : null}
    {diff.duplicate_staff_rows.length ? <Section title={t`Roles you already hold`}>
      <p className="text-sm text-muted">{t`These appear on both accounts; you keep one copy.`}</p>
      <Grants grants={diff.duplicate_staff_rows} empty="" /></Section> : null}
    <Section title={t`Records`}>
      <Counts rows={[[t`Moved to this account`, moves.repoint.rows], [t`Stay with the old account`, moves.keep_on_shell.rows],
        [t`One-per-person records checked`, moves.unique_resolve.rows], [t`Of those, kept on the old account`, moves.unique_resolve.kept_on_shell]]} />
    </Section>
    {charges.length ? <Section title={t`Pending charges this link will cancel`}>
      <ul className="grid gap-2 text-sm">{charges.map(charge => <li key={charge.id}>
        {formatNumber(Number(charge.amount), { style: "currency", currency: charge.currency.toUpperCase() })}
      </li>)}</ul>
    </Section> : null}
    <Section title={t`Conflicts`}>
      {conflicts.length ? <ul className="grid gap-2 text-sm">{conflictKinds(conflicts).map(conflict => <li key={`${conflict.label}:${conflict.kept}`}
        className="break-words rounded-control border border-line p-3"><span className="font-semibold text-ink">{conflict.label}</span>
        <span className="block text-muted">{conflict.kept ? t`the old account's value stays with it` : t`this account's value is kept`}</span></li>)}</ul>
        : <p className="text-sm text-muted">{t`No conflicts.`}</p>}
    </Section>
  </div>;
}

export function ConfirmStep({ preview, understood, onUnderstood }: { preview: MergePreview; understood: boolean; onUnderstood: (value: boolean) => void }) {
  const name = preview.source.display_name || preview.source.username;
  return <div className="grid gap-4">
    <p>{t`After linking, `}<strong>{name}</strong> {t` stops signing in. Its roles and history live in this account.`}</p>
    {preview.grace_opens ? <p className="text-sm text-muted">{t`Next you'll be asked to set up two-step sign-in for your new staff roles.`}</p> : null}
    <label className="flex min-h-11 items-start gap-3">
      <input type="checkbox" className="mt-1 h-5 w-5 shrink-0 accent-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
        checked={understood} onChange={event => onUnderstood(event.target.checked)} />
      <span>{t`I understand the other account stops signing in and this can't be undone`}</span>
    </label>
  </div>;
}

/** Sits on the result panel's solid tone, so it inherits that ink instead of using surface tokens. */
export function ResultCounts({ result }: { result: MergeResult }) {
  const { counts } = result;
  const rows: [string, number][] = [[t`Records moved`, counts.repointed], [t`Kept on the old account`, counts.kept_on_shell],
    [t`One-per-person records moved`, counts.unique_moved], [t`One-per-person records kept`, counts.unique_kept], [t`Old sign-ins ended`, counts.revoked]];
  return <div className="grid gap-4">
    <dl className="grid gap-2 sm:grid-cols-2">{rows.map(([label, value]) => <div key={label} className="rounded-control border border-current p-3">
      <dt className="text-sm">{label}</dt><dd className="text-lg font-semibold tabular-nums">{value}</dd></div>)}</dl>
    {result.roles_gained.length ? <div className="grid gap-2"><h3 className="font-semibold">{t`Staff roles added`}</h3>
      <ul className="grid gap-1">{result.roles_gained.map(grant => <li key={grant.makerspace.id}>
        {grant.makerspace.name}: {grant.roles.map(roleLabel).join(", ")}</li>)}</ul></div> : null}
  </div>;
}
