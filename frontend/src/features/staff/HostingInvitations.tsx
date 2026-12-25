import { Trans } from "@lingui/react/macro";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ActionControl, EmptyState, ErrorText, Field, ListRow, Pagination, RelativeTime, StatusPill } from "../../components/ui";
import type { Tone } from "../../components/ui";
import {
  useCancelHostingInvitation,
  useCreateHostingInvitation,
  useHostingAvailability,
  useHostingInvitations,
  type HostingInvitation,
  type HostingInvitationCreated,
  type HostingScope,
} from "../hosting/hostingApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { UnitLimitNote, useUnitLimited } from "./units/unitLimit";
import { anyFilled, useUnsavedWork } from "../../lib/unsavedWork";

const PAGE_SIZE = 24;
const EMPTY = { invitee_email: "", space_name: "", note: "" };
const statusLabels = (): Record<HostingInvitation["display_status"], { label: string; tone: Tone }> => ({
  invited: { label: t`Invited`, tone: "accent" },
  pending_verification: { label: t`Confirming email`, tone: "warn" },
  submitted: { label: t`In review`, tone: "info" },
  accepted: { label: t`Accepted`, tone: "success" },
  rejected: { label: t`Not accepted`, tone: "danger" },
  withdrawn: { label: t`Withdrawn`, tone: "neutral" },
  expired: { label: t`Expired`, tone: "neutral" },
});

function cancellable(invitation: HostingInvitation) {
  return invitation.display_status !== "expired" && (invitation.status === "invited" || invitation.status === "pending_verification");
}

function CreatedInvitation({ invitation, onDone }: { invitation: HostingInvitationCreated; onDone: () => void }) {
  const [copyStatus, setCopyStatus] = useState<"copied" | "manual" | null>(null);
  const linkInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (copyStatus === "manual") {
      linkInput.current?.focus();
      linkInput.current?.select();
    }
  }, [copyStatus]);

  async function copyLink() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(invitation.invite_url);
        setCopyStatus("copied");
        return;
      }
    } catch {
      // Clipboard access can be refused by the browser.
    }
    setCopyStatus("manual");
  }

  return <div className="mt-4 rounded-xl border border-success bg-success-soft p-4 text-success-ink">
    <LiveStatus className="font-semibold">{t`Copy this link now. It won't be shown again.`}</LiveStatus>
    {copyStatus === "manual" ? <Field label={t`Invitation link`}>
      <input ref={linkInput} className="desk-input" readOnly value={invitation.invite_url} onFocus={event => event.currentTarget.select()} />
    </Field> : <p className="mt-1 break-all code-text text-xs">{invitation.invite_url}</p>}
    <ul className="mt-2 grid gap-1 text-sm">
      <li>{invitation.delivery_status === "sent" ? t`Email sent` : invitation.delivery_status === "pending" || invitation.delivery_status === "sending" ? t`Email queued. It is being sent now` : t`Email could not be sent — share the link yourself`}</li>
      <li>{invitation.join_offered ? t`They can join your organization` : t`They'll create their own organization`}</li>
    </ul>
    <div className="mt-3 flex flex-wrap items-center gap-2">
      {copyStatus !== "manual" ? <button className="desk-button" type="button" onClick={() => { void copyLink(); }}>{t`Copy link`}</button> : null}
      {copyStatus === "copied" ? <LiveStatus as="span" className="text-sm">{t`Copied`}</LiveStatus> : null}
      <button className="desk-button" type="button" onClick={onDone}>{t`Done`}</button>
    </div>
  </div>;
}

/** Staff invite another makerspace to managed hosting. The link is shown once, from the create response only. */
export function HostingInvitations({ scope }: { scope: HostingScope }) {
  const available = useHostingAvailability();
  const [page, setPage] = useState(1);
  const [form, setForm] = useState(EMPTY);
  const [created, setCreated] = useState<HostingInvitationCreated | null>(null);
  const [alreadyInvited, setAlreadyInvited] = useState(false);
  const submitting = useRef(false);
  useUnsavedWork(anyFilled(form));
  const invitations = useHostingInvitations(scope, page, available);
  useStepBackPage(invitations, page, setPage);
  const create = useCreateHostingInvitation(scope);
  const cancel = useCancelHostingInvitation(scope);
  // An invitation speaks for the whole space. An organization's own invitations are never limited to a unit.
  const ofSpace = "makerspaceId" in scope;
  const limited = useUnitLimited(ofSpace ? scope.makerspaceId : 0, ofSpace && available);
  if (!available) return null;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (submitting.current) return;
    submitting.current = true;
    setAlreadyInvited(false);
    create.mutate({
      invitee_email: form.invitee_email.trim(),
      ...(form.space_name.trim() ? { space_name: form.space_name.trim() } : {}),
      ...(form.note.trim() ? { note: form.note.trim() } : {}),
    }, {
      onSuccess: (invitation) => {
        setAlreadyInvited(invitation.delivery_status === "already_created");
        setCreated(invitation.invite_url ? invitation : null);
        setForm(EMPTY);
      },
      onSettled: () => { submitting.current = false; },
    });
  }
  const set = (key: keyof typeof EMPTY, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const data = invitations.data;
  const statuses = statusLabels();
  return (
    <section className="rounded-xl border border-line bg-bg p-4" aria-labelledby="hosting-invitations-heading">
      <h3 className="title-section" id="hosting-invitations-heading">{t`Hosting invitations`}</h3>
      <p className="mt-1 text-sm text-muted">{t`Invite another makerspace to request hosting on Space Works. The platform team reviews every request.`}</p>
      {limited ? <div className="mt-4"><UnitLimitNote /></div> : <form className="mt-4 grid gap-4" onSubmit={submit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t`Their email`}>
            <input className="desk-input" type="email" required maxLength={254} autoComplete="off" value={form.invitee_email} onChange={(event) => set("invitee_email", event.target.value)} />
          </Field>
          <Field label={t`Space name (optional)`}>
            <input className="desk-input" maxLength={200} value={form.space_name} onChange={(event) => set("space_name", event.target.value)} />
          </Field>
        </div>
        <Field label={t`Note (optional)`} hint={t`${ph({ noteCount: form.note.length })}/500 · Included in the invitation.`}>
          <textarea className="desk-input min-h-20" maxLength={500} value={form.note} onChange={(event) => set("note", event.target.value)} />
        </Field>
        <button className="desk-button-primary w-fit" type="submit" disabled={create.isPending}>{create.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send invitation`}</button>
        {create.error ? <p className="text-sm text-danger" role="alert">{create.error.message}</p> : null}
      </form>}
      {created ? <CreatedInvitation key={created.id} invitation={created} onDone={() => setCreated(null)} /> : null}
      {alreadyInvited ? <LiveStatus className="mt-3 text-sm text-muted">{t`This invitation is already open.`}</LiveStatus> : null}

      {invitations.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
      {invitations.isError ? <ErrorText resource={t`hosting invitations`} onRetry={isRetryable(invitations.error) ? () => { void invitations.refetch(); } : undefined} /> : null}
      {cancel.error ? <ErrorText message={cancel.error.message} /> : null}
      {data && !data.results.length ? <EmptyState message={t`No hosting invitations yet.`} /> : null}
      {data?.results.length ? <div className="mt-5 grid gap-3">{data.results.map((invitation) => {
        const status = statuses[invitation.display_status] ?? { label: t`Unknown`, tone: "neutral" as const };
        return <ListRow key={invitation.id} title={invitation.space_name || t`Makerspace invitation`}
          identity={{ kind: "icon", icon: "Building2", tone: "accent" }}
          meta={<><Trans>Sent <RelativeTime date={invitation.created_at} inline /></Trans>{invitation.invite_expires_at ? <>{" · "}<Trans>Link expires <RelativeTime date={invitation.invite_expires_at} inline /></Trans></> : null}</>}
          right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={status.label} tone={status.tone} />
            {!limited && cancellable(invitation) ? <ActionControl action={{ label: t`Cancel invitation`, tone: "danger", disabled: cancel.isPending, disabledReason: t`Wait for the current cancellation.`,
              confirm: { title: t`Cancel this invitation?`, message: t`The link stops working. Send a new invitation if they still want to host here.`, confirmLabel: t`Cancel invitation` },
              onClick: () => cancel.mutate(invitation.id) }} /> : null}</div>} />;
      })}</div> : null}
      {data && data.count > PAGE_SIZE ? <div className="mt-3"><Pagination page={page} totalPages={Math.ceil(data.count / PAGE_SIZE)}
        onChange={setPage} count={data.count} pageSize={PAGE_SIZE} /></div> : null}
    </section>
  );
}
