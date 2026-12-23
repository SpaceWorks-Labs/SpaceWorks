import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Field, SearchField } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { staffRequest } from "../../../lib/api";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { ActionDialog, actionFieldErrors } from "./ActionDialog";
import { requestedKind, useHostingDecision, type ApproveBody, type ApproveResult, type HostingRequestRow } from "./onboardingApi";
import type { Page } from "./spacesApi";

const INVITATION = (): Record<string, string> => ({ sent: t`The Space Manager invitation was emailed.`, skipped: t`No invitation was sent.`,
  unavailable: t`Email is not configured, so no invitation was sent.` });

/** Approve creates the space, links it to its owner organization and (by default) invites the applicant as Space Manager. */
export function ApproveRequestDialog({ request, onClose }: { request: HostingRequestRow; onClose: () => void }) {
  const [name, setName] = useState(request.space_name);
  const [slug, setSlug] = useState(request.proposed_slug);
  const [owner, setOwner] = useState<"applicant" | "new" | "existing">("applicant");
  const [orgName, setOrgName] = useState(request.new_organization_name || request.space_name);
  const [orgId, setOrgId] = useState("");
  const [orgSearch, setOrgSearch] = useState("");
  const [invite, setInvite] = useState(true);
  const term = useDebouncedValue(orgSearch.trim(), 300);
  const organizations = useQuery({ queryKey: ["organizations", "platform-picker", term], enabled: owner === "existing",
    queryFn: () => staffRequest<Page<{ id: number; name: string }>>(
      term ? `/admin/organizations/?${new URLSearchParams({ search: term })}` : "/admin/organizations/", {}, "platform") });
  const searching = term !== orgSearch.trim() || organizations.isLoading;
  const approve = useHostingDecision<ApproveResult>(request.id, "approve");
  const canSubmit = name.trim().length >= 2 && (owner === "applicant" || (owner === "new" ? orgName.trim().length >= 2 : Boolean(orgId)));
  const applicantChoice = request.organization_choice === "join" ? t`Join the inviting organization`
    : request.new_organization_name || t`Create my own organization`;
  const fields = ["name", "slug", ...(owner === "new" ? ["new_organization_name"] : owner === "existing" ? ["organization_id"] : [])];
  const submit = () => {
    // Decision 295: the kind travels with the approval (shown only once the route honours it).
    const body: ApproveBody = { name: name.trim(), invite_manager: invite, ...(slug.trim() ? { slug: slug.trim() } : {}),
      ...(requestedKind(request) === "organization" ? { kind: "organization" as const } : {}),
      ...(owner === "new" ? { new_organization_name: orgName.trim() } : {}),
      ...(owner === "existing" ? { organization_id: Number(orgId) } : {}) };
    approve.mutate(body, { onSuccess: (result) => { toast(t`${ph({ makerspaceName: result.makerspace.name })} was created. ${ph({ invitation: INVITATION()[result.invitation] ?? "" })}`); onClose(); } });
  };
  const errors = actionFieldErrors(approve.error, fields);
  return <ActionDialog title={t`Approve and create the space`} confirmLabel={t`Approve`} pending={approve.isPending} error={approve.error}
    fields={fields} canSubmit={canSubmit} onCancel={onClose} onSubmit={submit}
    message={t`Creates the space for ${ph({ applicantName: request.applicant_name })} (${ph({ applicantEmail: request.applicant_email })}).`}>
    <Field label={t`Space name`} error={errors.on("name")}><input className="desk-input" value={name} maxLength={200} onChange={event => setName(event.target.value)} /></Field>
    <Field label={t`Web address`} hint={t`Lowercase letters, numbers and hyphens. Leave empty to derive it from the name.`} error={errors.on("slug")}>
      <input className="desk-input" value={slug} maxLength={50} autoCapitalize="none" spellCheck={false} onChange={event => setSlug(event.target.value)} />
    </Field>
    <fieldset className="grid gap-2">
      <legend className="mb-1 text-sm font-semibold text-ink">{t`Owner organization`}</legend>
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
        <input type="radio" name="owner" checked={owner === "applicant"} onChange={() => setOwner("applicant")} />
        <span>{t`As the applicant asked`} <span className="block text-muted">{applicantChoice}</span></span>
      </label>
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
        <input type="radio" name="owner" checked={owner === "new"} onChange={() => setOwner("new")} />{t`A new organization`}</label>
      <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
        <input type="radio" name="owner" checked={owner === "existing"} onChange={() => setOwner("existing")} />{t`An existing organization`}</label>
    </fieldset>
    {owner === "new" ? <Field label={t`New organization name`} error={errors.on("new_organization_name")}>
      <input className="desk-input" value={orgName} maxLength={200} onChange={event => setOrgName(event.target.value)} />
    </Field> : owner === "existing" ? <>
      <Field label={t`Search organizations`}>
        <SearchField className="desk-input" value={orgSearch} onChange={event => { setOrgSearch(event.target.value); setOrgId(""); }} />
      </Field>
      <Field label={t`Existing organization`} hint={organizations.isError ? t`Couldn't load organizations.` : undefined} error={errors.on("organization_id")}>
        <select className="desk-input" value={orgId} disabled={searching} onChange={event => setOrgId(event.target.value)}>
          <option value="">{searching ? t`Loading…` : t`Choose an organization`}</option>
          {(organizations.data?.results ?? []).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
        </select>
      </Field>
    </> : null}
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={invite} onChange={event => setInvite(event.target.checked)} />{t`Email the applicant a Space Manager invitation`}</label>
  </ActionDialog>;
}
