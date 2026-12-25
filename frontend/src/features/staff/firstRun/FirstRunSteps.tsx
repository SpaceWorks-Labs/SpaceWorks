import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { ImageUploader } from "../ImageUploader";
import { MakerspaceHoursEditor } from "../MakerspaceHoursEditor";
import { hoursDraft, serializeHours, validateHours, type MakerspaceProfile } from "../makerspaceProfileForm";
import { StaffRoleFields, validRoleSet, type RoleDraft } from "../panels/staffRoles/StaffRoleEditor";
import { deliveryText, grantStaffRole, listStaffRoles, staffRoleErrorText } from "../panels/staffRoles/staffRolesApi";
import type { Makerspace } from "../panels/shared";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Each step saves through the same endpoint its Settings page uses, then refreshes setup progress. */
/** `onStatus` lets the wizard footer show a pending save and disable "Save and continue" while no form can save (UX-B). */
export type StepStatus = { pending: boolean; blocked: boolean };
type StepProps = { makerspace: Makerspace; onSaved: () => void; onStatus?: (status: StepStatus) => void };

function useReportStatus(onStatus: StepProps["onStatus"], pending: boolean, blocked: boolean) {
  useEffect(() => { onStatus?.({ pending, blocked }); }, [onStatus, pending, blocked]);
}

/** Mutation state reaches React a tick after `mutate`, so a second click in that tick needs a ref, not `isPending`. */
function useOnce() {
  const busy = useRef(false);
  return { start: () => { if (busy.current) return false; busy.current = true; return true; }, done: () => { busy.current = false; } };
}

function useRefresh(space: number) {
  const client = useQueryClient();
  return (...keys: unknown[][]) => {
    for (const key of [["setup-state", space], ["staff", "makerspaces"], ["makerspaces"], ["makerspace-settings", space], ...keys]) {
      void client.invalidateQueries({ queryKey: key });
    }
  };
}

const message = (error: unknown) => error instanceof Error ? error.message : t`Something went wrong. Try again.`;

export function NameStep({ makerspace, onSaved, onStatus }: StepProps) {
  const refresh = useRefresh(makerspace.id);
  const [name, setName] = useState(makerspace.name);
  const once = useOnce();
  const save = useMutation({
    mutationFn: () => staffRequest(`/admin/makerspaces/${makerspace.id}`, { method: "PATCH", body: JSON.stringify({ name: name.trim() }) }),
    onSuccess: () => { refresh(); onSaved(); },
    onSettled: once.done,
  });
  useReportStatus(onStatus, save.isPending, false);
  const errors = placeFieldErrors(save.error, ["name"]);
  const submit = () => {
    if (save.isPending) return;
    if (name.trim() === makerspace.name.trim()) onSaved();
    else if (name.trim() && once.start()) save.mutate();
  };
  return <form id="first-run-step" className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
    <Field label={t`Space name`} hint={t`You can change it later in Settings › Profile & location.`} error={errors.on("name")}>
      <input className="desk-input w-full" required maxLength={200} value={name} disabled={save.isPending} onChange={event => setName(event.target.value)} />
    </Field>
    {errors.general ? <ErrorText message={errors.general} onRetry={name.trim() && isRetryable(save.error) ? submit : undefined} /> : null}
  </form>;
}

export function LogoStep({ makerspace }: StepProps) {
  const refresh = useRefresh(makerspace.id);
  return <div className="grid gap-3">
    <ImageUploader endpoint={`/admin/makerspace/${makerspace.id}/logo`} currentUrl={makerspace.logo_url} label={t`Logo`} fit="contain"
      onChanged={() => refresh(["public-makerspaces"], ["tenant-bootstrap"])} />
    <p className="text-sm text-muted">{t`A square image works best. You can replace it any time in Settings › Branding & public site.`}</p>
  </div>;
}

export function HoursStep({ makerspace, onSaved, onStatus }: StepProps) {
  const refresh = useRefresh(makerspace.id);
  const client = useQueryClient();
  const path = `/admin/makerspace/${makerspace.id}/profile`;
  const profile = useQuery({ queryKey: ["makerspace-profile", makerspace.id], queryFn: () => staffRequest<MakerspaceProfile>(path) });
  const [hours, setHours] = useState(() => hoursDraft({}));
  const [invalid, setInvalid] = useState<string | null>(null);
  const once = useOnce();
  useEffect(() => {
    if (!profile.data) return;
    const current = hoursDraft(profile.data.opening_hours);
    // Nothing set yet: start from a weekday 09:00-17:00 week the manager can adjust.
    const weekday = [{ start: "09:00", end: "17:00" }];
    setHours(current.configured || current.exceptions.length ? current : {
      ...current, configured: true, weekly: { ...current.weekly, mon: weekday, tue: weekday, wed: weekday, thu: weekday, fri: weekday },
    });
  }, [profile.data]);
  const save = useMutation({
    mutationFn: () => staffRequest<MakerspaceProfile>(path, { method: "PATCH", body: JSON.stringify({ opening_hours: serializeHours(hours) }) }),
    onSuccess: updated => { client.setQueryData(["makerspace-profile", makerspace.id], updated); refresh(); onSaved(); },
    onSettled: once.done,
  });
  useReportStatus(onStatus, save.isPending, !profile.isSuccess);
  if (profile.isPending) return <LogoLoader label={t`Loading your hours…`} />;
  if (profile.error) return <ErrorText message={t`Couldn't load your hours. Skip this step and set them later in Settings.`} />;
  const submit = () => {
    const problem = validateHours(hours);
    setInvalid(problem);
    if (!problem && once.start()) save.mutate();
  };
  return <form id="first-run-step" className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
    <p className="text-sm text-muted">{t`Times use ${ph({ timezone: profile.data.timezone })}. Change the timezone in Settings › Profile & location.`}</p>
    <MakerspaceHoursEditor value={hours} onChange={value => { setHours(value); setInvalid(null); }} />
    {invalid ? <ErrorText message={invalid} /> : null}
    {save.error ? <ErrorText message={message(save.error)} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
  </form>;
}

export function StaffStep({ makerspace }: StepProps) {
  const roles = useQuery({ queryKey: ["staff-roles", makerspace.id, "wizard"], queryFn: () => listStaffRoles(makerspace.id, 1, false) });
  const refresh = useRefresh(makerspace.id);
  const [email, setEmail] = useState("");
  useUnsavedWork(email !== "");
  const [draft, setDraft] = useState<RoleDraft>({ roles: [], machine_type_ids: [], machine_ids: [] });
  const [sent, setSent] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const invite = useMutation({
    mutationFn: () => grantStaffRole(makerspace.id, { email: email.trim(), ...draft }),
    onSuccess: result => {
      setSent(list => [...list, email.trim()]); setNotice(deliveryText(result.delivery_status));
      setEmail(""); setDraft({ roles: [], machine_type_ids: [], machine_ids: [] }); refresh(["staff", "invitations", makerspace.id]);
    },
  });
  if (roles.isPending) return <LogoLoader label={t`Loading staff roles…`} />;
  if (roles.error) return <ErrorText message={staffRoleErrorText(roles.error)} />;
  const policy = roles.data.policy;
  if (!policy.email_invites_available) {
    return <p className="text-sm text-muted">{t`Email isn't set up for this space yet, so invitations can't be sent. Ask your platform administrator, or give a staff role to an existing member in People › Staff & roles.`}</p>;
  }
  const ready = email.trim().length > 0 && validRoleSet(policy, draft.roles);
  const submit = () => { if (ready && !invite.isPending) invite.mutate(); };
  const errors = placeFieldErrors(invite.error, ["email"], invite.error ? staffRoleErrorText(invite.error) : "");
  return <form id="first-run-invite" className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
    <fieldset disabled={invite.isPending} className="grid min-w-0 gap-3">
      <legend className="sr-only">{t`Invite a staff member`}</legend>
      <Field label={t`Their email`} hint={t`They accept while signed in, or create an account with this address.`} error={errors.on("email")}>
        <input className="desk-input w-full" type="email" maxLength={254} autoComplete="off" value={email} onChange={event => setEmail(event.target.value)} />
      </Field>
      <StaffRoleFields policy={policy} draft={draft} onChange={setDraft} />
    </fieldset>
    <button type="submit" className="desk-button w-fit" disabled={!ready || invite.isPending}>{invite.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send invitation`}</button>
    {errors.general ? <ErrorText message={errors.general} onRetry={ready && isRetryable(invite.error) ? submit : undefined} /> : null}
    {email.trim() && !invite.isPending ? <p className="text-sm text-warn-ink">{t`This invitation isn't sent yet. Press Send invitation before you finish, or it won't be sent.`}</p> : null}
    {notice ? <LiveStatus className="text-sm">{notice}</LiveStatus> : null}
    {sent.length ? <p className="text-sm text-muted">{t`Invited so far: ${ph({ sent: sent.join(", ") })}`}</p> : null}
  </form>;
}
