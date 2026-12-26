import { ph, plural, t } from "@lingui/core/macro";
import { useId, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock, ListRow, Modal, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { invalidateInventoryViews } from "../queryInvalidation";
import { type Makerspace, useStaffGet } from "./shared";
import type { AccountabilityResponse, Offender } from "./AccountabilityTypes";
import { AccountabilityPause } from "./AccountabilityPause";
import { ProblemReportCard } from "./ProblemReportCard";
import { ListLayout } from "../../../components/layouts";
import { opsQueryState, opsStatusLabel, useOpsTabs } from "../opsPresentation";
import { BoxArt } from "../../../components/BoxSpinner";
import { RouteLink } from "../../../components/ui/RouteLink";
import { useCrossLink } from "../crossLinks/staffHref";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export function AccountabilityPanel({ makerspace, isSuperadmin, inventoryView = false }: { makerspace: Makerspace; isSuperadmin: boolean;
  /** IN8 (decision 248): the Inventory Manager's read-only view: overdue and repeat damage, no restrictions or problem reports. */
  inventoryView?: boolean }) {
  const queryClient = useQueryClient();
  const restrictionFormId = useId();
  // DEEP-UX-3: every name is a way into that person's member 360; loans open through the tenant-aware link.
  const link = useCrossLink();
  const personLink = (id: number | null | undefined, name: string) => {
    const href = id ? link("members", { member: id }) : undefined;
    return href ? <RouteLink className="desk-button" href={href} aria-label={t`Open ${name}'s activity`}>{t`View person`}</RouteLink> : null;
  };
  const [restrictionTarget, setRestrictionTarget] = useState<Pick<Offender, "requester_id" | "username"> | null>(null);
  const [restoreTarget, setRestoreTarget] = useState<Pick<Offender, "requester_id" | "username"> | null>(null);
  const [restrictionReason, setRestrictionReason] = useState("");
  useUnsavedWork(Boolean(restrictionTarget) && restrictionReason !== "");
  const report = useStaffGet<AccountabilityResponse>(["accountability", makerspace.id], `/admin/makerspace/${makerspace.id}/accountability`);
  const data = report.data;
  const anonymous = data?.anonymous_accountability;
  // An empty (or unknown) `section` param means every section, as before the redesign.
  const tabs = useOpsTabs("section", [
    { key: "all", label: t`All` },
    { key: "overdue", label: t`Overdue`, count: data?.overdue.length },
    ...(inventoryView ? [] : [{ key: "problems", label: t`Problems`, count: data?.problem_reports.length }]),
    { key: "offenders", label: t`Repeat offenders`, count: data?.repeat_offenders.length },
    ...(inventoryView ? [] : [{ key: "restricted", label: t`Restricted`, count: data?.restrictions.length }]),
  ], "all");
  const section = tabs.active;

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["accountability", makerspace.id] });
  };
  const refreshAfterTriage = () => {
    refresh();
    invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug);
    queryClient.invalidateQueries({ queryKey: ["needs-fix-shelf", makerspace.id] });
    queryClient.invalidateQueries({ queryKey: ["problem-reports", makerspace.id] });
  };
  const restrict = useMutation({
    mutationFn: ({ userId, reason }: { userId: number; reason: string }) =>
      staffRequest(`/admin/users/${userId}/restrict`, {
        method: "POST",
        body: JSON.stringify({ status: "restricted", reason }),
      }),
    onSuccess: refresh,
  });
  const restore = useMutation({
    mutationFn: (userId: number) => staffRequest(`/admin/users/${userId}/restore-access`, { method: "POST" }),
    onSuccess: refresh,
  });
  const closeRestrictionDialog = () => {
    setRestrictionTarget(null);
    setRestrictionReason("");
  };
  const submitRestriction = (event: FormEvent) => {
    event.preventDefault();
    const target = restrictionTarget;
    const reason = restrictionReason.trim();
    // The dialog stays open until the server agrees, so a refusal keeps the typed reason (decision 1121).
    if (target && reason && !restrict.isPending) restrict.mutate({ userId: target.requester_id, reason }, { onSuccess: closeRestrictionDialog });
  };

  const counts = { overdue: data?.overdue.length ?? 0, problems: data?.problem_reports.length ?? 0,
    offenders: data?.repeat_offenders.length ?? 0, restricted: data?.restrictions.length ?? 0 };
  const hasAnonymous = Boolean(anonymous && anonymous.total_issues > 0);
  const selectedCount = section === "all" ? counts.overdue + counts.problems + counts.offenders + counts.restricted : counts[section as keyof typeof counts];
  // In the combined view only sections with something in them are drawn, each under its own heading.
  const on = (key: keyof typeof counts) => section === "all" ? counts[key] > 0 || (key === "offenders" && hasAnonymous) : section === key;
  const heading = (label: string) => section === "all" ? <h2 className="title-section mt-2">{label}</h2> : null;
  const empty = section === "all" ? t`Nothing to follow up. No overdue loans, open problems or restrictions.` : { overdue: t`No overdue loans. Nice.`, problems: t`No open problem reports.`,
    offenders: t`No damage or loss on record against a named person.`, restricted: t`No one is restricted here.` }[section]!;
  // Restricting and restoring change a person's account everywhere, so only a platform administrator may.
  const restoreHint = isSuperadmin ? null : <p className="text-sm text-muted">{t`Only a platform administrator can restrict or restore an account in every space. Share the person's name and the reason with them. To stop someone in this space only, pause their membership.`}</p>;
  const status = (value: string) => <StatusPill label={opsStatusLabel(value)} tone={value === "active" ? "success" : "danger"} />;
  return <div onClickCapture={tabs.onClickCapture}>
    <ListLayout header={{ title: t`Accountability`, subtitle: inventoryView ? t`Overdue loans and repeat damage, read-only. Restrictions are handled by whoever manages members.` : t`Late, lost or damaged — and who it's tied to.` }}
      state={opsQueryState(report, "accountability")} tabs={tabs.tabs} activeTab={section}
      stats={[
        { label: t`Overdue loans`, value: data?.overdue.length ?? 0, href: tabs.href("overdue") },
        ...(inventoryView ? [] : [{ label: t`Open problems`, value: data?.problem_reports.length ?? 0, href: tabs.href("problems") }]),
        { label: t`Repeat offenders`, value: data?.repeat_offenders.length ?? 0, href: tabs.href("offenders") },
        ...(inventoryView ? [] : [{ label: t`Restricted`, value: data?.restrictions.length ?? 0, href: tabs.href("restricted") }]),
      ]} isEmpty={!selectedCount && !(["all", "offenders"].includes(section) && hasAnonymous)}
      empty={{ message: empty }} body={{ kind: "rows", rows: <>
        {on("overdue") ? <>{heading(t`Overdue loans`)}{data?.overdue.map(row => {
          const loanHref = row.type === "request" ? link("requests", { id: row.reference_id }) : link("direct", { loan: row.reference_id }); // UX-PRO-FIX-2: the desk opens this one handout
          return <ListRow key={row.type + "-" + row.reference_id}
          title={row.label || t`(unnamed)`} identity={{ kind: "avatar", name: row.requester_username, seed: row.requester_username }}
          meta={`${row.requester_username} · ${row.type === "direct" ? t`Direct handout` : t`Request`}`}
          right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={plural(ph({ daysOverdue: row.days_overdue }), { one: "Overdue # day", other: "Overdue # days" })} tone="danger" />
            {loanHref ? <RouteLink className="desk-button" href={loanHref}>{t`Open loan`}</RouteLink> : null}
            {personLink(row.requester_id, row.requester_username)}</div>} />; })}
          {data?.truncated.overdue ? <p className="text-sm text-muted">{t`Showing the earliest overdue loans only.`}</p> : null}</> : null}
        {on("problems") ? <>{heading(t`Open problems`)}{data?.problem_reports.map(row => <ProblemReportCard key={row.id} row={row}
          makerspace={makerspace} onTriaged={refreshAfterTriage} />)}
          {data?.truncated.problem_reports ? <p className="text-sm text-muted">{t`Showing the oldest open reports only.`}</p> : null}</> : null}
        {on("offenders") ? <>
          {heading(t`Repeat offenders`)}
          {restoreHint}
          {anonymous && anonymous.total_issues > 0 ? <div className="rounded-xl border border-line bg-surface p-4">
            <h2 className="title-section">{t`Account-less loans`}</h2>
            <p className="mt-2 text-sm">{plural(ph({ totalIssues: anonymous.total_issues }), { one: "# incident", other: "# incidents" })} · {plural(ph({ totalQuantity: anonymous.total_quantity }), { one: "# item", other: "# items" })}</p>
            <p className="mt-1 text-sm text-muted">{t`${ph({ damaged: anonymous.damaged })} damaged, ${ph({ missing: anonymous.missing })} missing. These have no person to rank or restrict, so they are reported as a total.`}</p>
          </div> : null}
          {data?.repeat_offenders.map(row => <ListRow key={row.requester_id} title={row.username}
            identity={{ kind: "avatar", name: row.username, seed: String(row.requester_id) }}
            meta={t`${ph({ damaged: row.damaged })} damaged · ${ph({ missing: row.missing })} missing · ${ph({ totalIssues: row.total_issues })} issues (${ph({ totalQuantity: row.total_quantity })} units)`}
            right={<div className="flex flex-wrap items-center gap-3">{status(row.access_status)}{personLink(row.requester_id, row.username)}
              {!inventoryView && row.membership_id ? <AccountabilityPause makerspace={makerspace} membershipId={row.membership_id} name={row.username} /> : null}
              {isSuperadmin ? row.access_status === "active"
                ? <button className="desk-button" type="button" disabled={restrict.isPending} onClick={() => setRestrictionTarget({ requester_id: row.requester_id, username: row.username })}>{t`Restrict…`}</button>
                : <button className="desk-button" type="button" disabled={restore.isPending} onClick={() => { restore.reset(); setRestoreTarget({ requester_id: row.requester_id, username: row.username }); }}>{restore.isPending && restore.variables === row.requester_id ? t`Restoring…` : t`Restore access…`}</button> : null}</div>} />)}
          {!data?.repeat_offenders.length ? <p className="text-sm text-muted">{empty}</p> : null}
          {data?.truncated.repeat_offenders ? <p className="text-sm text-muted">{t`Showing the top offenders only.`}</p> : null}
        </> : null}
        {on("restricted") ? <>{heading(t`Restricted`)}{section === "restricted" ? restoreHint : null}{data?.restrictions.map(row => <ListRow key={row.requester_id} title={row.username}
          identity={{ kind: "avatar", name: row.username, seed: String(row.requester_id) }}
          meta={row.restriction_reason ? t`Reason: ${ph({ restrictionReason: row.restriction_reason })}` : t`No reason recorded`} right={<div className="flex flex-wrap items-center gap-3">{status(row.access_status)}{personLink(row.requester_id, row.username)}
            {isSuperadmin ? <button className="desk-button" type="button" disabled={restore.isPending} onClick={() => { restore.reset(); setRestoreTarget({ requester_id: row.requester_id, username: row.username }); }}>{restore.isPending && restore.variables === row.requester_id ? t`Restoring…` : t`Restore access…`}</button> : null}</div>} />)}
          {data?.truncated.restrictions ? <p className="text-sm text-muted">{t`Showing only some of the restricted people, in name order.`}</p> : null}</> : null}
      </> }} detail={<>
        <ConfirmDialog open={restoreTarget !== null} title={t`Restore access for ${ph({ name: restoreTarget?.username ?? "" })}?`} message={t`They will be able to make requests again in every space.`}
          confirmLabel={t`Restore access`} pending={restore.isPending} error={restore.error} onCancel={() => { restore.reset(); setRestoreTarget(null); }}
          onConfirm={() => { if (restoreTarget) restore.mutate(restoreTarget.requester_id, { onSuccess: () => setRestoreTarget(null) }); }} />
      <Modal
        open={restrictionTarget !== null}
        onClose={() => { if (!restrict.isPending) { closeRestrictionDialog(); restrict.reset(); } }}
        busy={restrict.isPending}
        title={t`Restrict requester?`}
        footer={(
          <div className="desk-actions flex flex-wrap justify-end gap-2">
            <button className="desk-button" type="button" disabled={restrict.isPending} onClick={() => { closeRestrictionDialog(); restrict.reset(); }}>{t`Cancel`}</button>
            {/* Submit no-ops on a blank reason, so leaving it enabled renders a dead button that
                reports nothing. Disabling states the requirement instead of failing silently. */}
            <button className="desk-button-danger" type="submit" form={restrictionFormId} disabled={!restrictionReason.trim() || restrict.isPending}>
              {restrict.isPending ? <><BoxArt size={16} mono />{t`Restricting…`}</> : restrictionTarget ? t`Restrict ${ph({ restrictionTargetUsername: restrictionTarget.username })}` : t`Restrict requester`}
            </button>
          </div>
        )}
      >
        <form id={restrictionFormId} className="grid gap-3" onSubmit={submitRestriction}>
          <p className="text-sm text-muted">{restrictionTarget ? t`${ph({ restrictionTargetUsername: restrictionTarget.username })} will not be able to make new requests in any space.` : t`This person will not be able to make new requests in any space.`}</p>
          <p className="text-sm text-muted">{t`Add a reason to continue.`}</p>
          <label className="grid gap-2 text-sm font-semibold">
            <span>{t`Reason for restriction`}</span>
            <textarea
              className="desk-input min-h-24"
              required
              value={restrictionReason}
              onChange={(event) => setRestrictionReason(event.target.value)}
            />
          </label>
          {restrict.error ? <ErrorBlock error={restrict.error} /> : null}
        </form>
      </Modal>
      </>} />
  </div>;
}
