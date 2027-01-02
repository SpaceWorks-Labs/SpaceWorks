import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../StaffListContext";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorBlock, Field, ListRow, StatusPill } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { placeFieldErrors } from "../../../lib/api/errors";
import { formatZonedDateTime, knownZone, typedInstant } from "../../../lib/format";
import { listPlans, membershipPlanKeys } from "../membershipPlansApi";
import { lifecycleApi, lifecycleKeys, type InviteLink } from "../membershipLifecycleApi";
import { Panel } from "../panels/shared";
import { UnitPicker } from "../units/UnitPicker";
import { InviteGroupingPresets } from "./InviteGroupingPresets";
import { useMemberUnits } from "../units/unitsApi";
import { DateBox } from "../../../components/ui/DateBox";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useCopyText } from "../../../lib/useCopyText";
import { useUnsavedForm, useUnsavedWork } from "../../../lib/unsavedWork";

const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work.`);

/** X11: multi-use invite links with a use limit, expiry and revoke. The code is shown once.
 * With `unitsOn` (`membership.units`, parity O-B1) a link can also preselect a unit. */
export function InviteLinksManager({ makerspaceId, slug, unitsOn = false, groupingsOn = false }: { makerspaceId: number; slug: string; unitsOn?: boolean; groupingsOn?: boolean }) {
  const client = useQueryClient();
  const links = useQuery({ queryKey: lifecycleKeys.invites(makerspaceId), queryFn: () => lifecycleApi.invites(makerspaceId) });
  const plans = useQuery({ queryKey: membershipPlanKeys.plans(makerspaceId), queryFn: () => listPlans(makerspaceId) });
  const [label, setLabel] = useState("");
  const [planId, setPlanId] = useState("");
  const [maxUses, setMaxUses] = useState("25");
  const uses = parseIntegerDraft(maxUses, 1, 99999); // blank is refused, never "no limit" (line-web-04b r6)
  const [expiresAt, setExpiresAt] = useState("");
  // A link stops at a time of the space, typed and shown on its clock (decision 2306, space-clock-r3 F2).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  useUnsavedWork([label, expiresAt].some(Boolean));
  const usesSent = useUnsavedForm(maxUses);
  const clip = useCopyText(t`Couldn't copy. Select the link above and copy it yourself.`);
  const [unitId, setUnitId] = useState<number | null>(null);
  const [presets, setPresets] = useState<Record<string, number>>({});
  const units = useMemberUnits(makerspaceId, { enabled: unitsOn });
  const unitName = (id?: number | null) => units.data?.units.find((unit) => unit.id === id)?.name;
  const [created, setCreated] = useState<InviteLink | null>(null);
  const [revoking, setRevoking] = useState<InviteLink | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: lifecycleKeys.invites(makerspaceId) });
  const create = useMutation({
    mutationFn: () => lifecycleApi.createInvite(makerspaceId, { label: label.trim(), plan_id: planId ? Number(planId) : null,
      max_uses: uses.value ?? Number.NaN, expires_at: typedInstant(expiresAt, spaceZone), ...(unitsOn && unitId !== null ? { unit_id: unitId } : {}),
      ...(groupingsOn && Object.keys(presets).length ? { grouping_values: presets } : {}) }),
    onSuccess: (link) => { setCreated(link); setLabel(""); setExpiresAt(""); setPresets({}); void refresh(); },
  });
  const revoke = useMutation({ mutationFn: (id: number) => lifecycleApi.revokeInvite(id), onSuccess: () => { void refresh(); } });
  const shareUrl = created?.code ? `${window.location.origin}/m/${slug}/join?invite=${encodeURIComponent(created.code)}` : "";
  // UX-B: a create 400 sits on the field it names; anything else (unit, groupings, a revoke failure) stays in the alert.
  const placed = placeFieldErrors(create.error, ["label", "plan_id", "max_uses", "expires_at"], create.error ? errorText(create.error) : "");
  const failure = placed.general || (revoke.error ? errorText(revoke.error) : "");
  return <Panel title={t`Invite links`}>
    <p className="mb-3 text-sm text-muted">{t`A link lets people join even when the space or plan is invite-only. Each use is counted; revoke a link at any time.`}</p>
    {created?.code ? <LiveStatus as="div" className="mb-3 grid gap-1 rounded-xl border border-line p-3 text-sm">
      <span>{t`Copy this link now; it is not shown again.`}</span>
      <input className="desk-input" readOnly value={shareUrl} aria-label={t`New invite link`} onFocus={(event) => event.target.select()} />
      <button type="button" className="desk-button min-h-11 w-fit" onClick={() => void clip.copy(shareUrl)}>{clip.status === "copied" ? t`Copied` : t`Copy link`}</button>
      {clip.message ? <p role={clip.role} className={clip.status === "failed" ? "text-danger" : "text-muted"}>{clip.message}</p> : null}
    </LiveStatus> : null}
    {links.isError ? <ErrorBlock error={links.error} resource={t`invite links`} onRetry={() => { void links.refetch(); }} /> : null}
    {links.isSuccess && !links.data.length ? <EmptyState message={t`No invite links yet.`} /> : null}
    {links.data?.map((link) => <ListRow key={link.id} title={link.label || t`Link #${ph({ linkId: link.id })}`} identity={{ kind: "icon", icon: "Mail", tone: "accent" }}
      meta={<>{link.plan_name || t`Default plan`}{groupingsOn && link.grouping_values && Object.keys(link.grouping_values).length ? ` · ${plural(ph({ count: Object.keys(link.grouping_values).length }), { one: "# preset grouping", other: "# preset groupings" })}` : ""}{unitsOn && link.unit ? ` · ${unitName(link.unit) ?? t`Unit #${ph({ unit: link.unit })}`}` : ""} · {t`${ph({ uses: link.uses })}/${ph({ maxUses: link.max_uses })} used`}{link.expires_at ? ` · ${t`Stops working on ${ph({ expiry: formatZonedDateTime(link.expires_at, spaceZone) })}`}` : ""}</>}
      right={<div className="flex flex-wrap items-center gap-2">
        <StatusPill tone={link.live ? "success" : "neutral"} label={link.live ? t`Live` : link.revoked_at ? t`Revoked` : t`Used up or expired`} />
        {link.live ? <button className="desk-button" type="button" disabled={revoke.isPending} onClick={() => setRevoking(link)}>{t`Revoke…`}</button> : null}
      </div>} />)}
    <form className={`mt-4 grid gap-2 ${unitsOn ? "sm:grid-cols-3 lg:grid-cols-6" : "sm:grid-cols-3 lg:grid-cols-5"}`} aria-label={t`New invite link`} onSubmit={(event) => { event.preventDefault(); create.mutate(undefined, { onSuccess: usesSent }); }}>
      <Field label={t`Label`} error={placed.on("label")}><input className="desk-input" maxLength={120} value={label} onChange={(event) => setLabel(event.target.value)} /></Field>
      <Field label={t`Plan`} error={placed.on("plan_id")}><select className="desk-input max-w-full" value={planId} onChange={(event) => setPlanId(event.target.value)}>
        <option value="">{t`Space default`}</option>
        {(plans.data ?? []).filter((plan) => plan.is_active).map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}</select></Field>
      {unitsOn ? <UnitPicker makerspaceId={makerspaceId} value={unitId} onChange={setUnitId} label={t`Unit`} noneLabel={t`Joiner chooses`} /> : null}
      <Field label={t`Uses`} error={uses.error ?? placed.on("max_uses")}><input className="desk-input" inputMode="numeric" value={maxUses} onChange={(event) => setMaxUses(event.target.value)} /></Field>
      <Field label={spaceZone ? t`Stops working on (optional; space time, ${ph({ spaceZone })})` : t`Stops working on (optional)`} error={placed.on("expires_at")}><DateBox className="desk-input" type="datetime-local" value={expiresAt} onChange={(event) => setExpiresAt(event.target.value)} /></Field>
      {groupingsOn ? <InviteGroupingPresets makerspaceId={makerspaceId} value={presets} onChange={setPresets} /> : null}
      <div className="flex items-end"><button className="desk-button-primary" type="submit"
        disabled={create.isPending || uses.value === null}>{t`Create link`}</button></div>
    </form>
    {!plans.data && plans.error ? <ErrorBlock error={plans.error} resource={t`the membership plans`} onRetry={() => { void plans.refetch(); }} /> : null}
    {failure ? <p role="alert" className="mt-2 text-sm text-danger">{failure}</p> : null}
    {/* UX-PRO M3: revoking stops a link other people may already hold, so it asks first. */}
    <ConfirmDialog open={revoking !== null} tone="danger" title={revoking?.label ? t`Revoke ${ph({ revokingLabel: revoking.label })}?` : t`Revoke this link?`}
      message={t`Anyone holding the link can no longer join with it. People who already joined are not affected.`}
      confirmLabel={t`Revoke link`} pending={revoke.isPending} onCancel={() => setRevoking(null)}
      onConfirm={() => { if (revoking) revoke.mutate(revoking.id, { onSettled: () => setRevoking(null) }); }} />
  </Panel>;
}
