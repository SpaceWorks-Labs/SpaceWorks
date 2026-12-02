import { QueryErrors } from "../../components/ui/QueryErrors";
import { t } from "@lingui/core/macro";
import { SettingsActions, SettingsRow } from "../../components/ui";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { accountKey, editProfile, ownProfile, type AccountProfile } from "./memberAccountApi";
import { LogoLoader } from "../../components/LogoLoader";

function ProfileForm({ makerspaceId, profile }: { makerspaceId: number; profile: AccountProfile }) {
  const [draft, setDraft] = useState(profile);
  const client = useQueryClient();
  const save = useMutation({ mutationFn: () => editProfile(makerspaceId, draft), onSuccess: () => client.invalidateQueries({ queryKey: ["member"] }) });
  const limits = { display_name: 200, first_name: 150, last_name: 150, phone: 32 };
  const labels = { display_name: t`Display name`, first_name: t`First name`, last_name: t`Last name`, phone: t`Contact phone` };
  return <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
    {(Object.keys(labels) as (keyof AccountProfile)[]).map(name => <SettingsRow key={name} label={labels[name]} htmlFor={`account-${name}`}><input id={`account-${name}`} className="desk-input w-full" maxLength={limits[name]} value={draft[name]} onChange={event => setDraft({ ...draft, [name]: event.target.value })} /></SettingsRow>)}
    <p className="text-sm text-muted">{t`These contact fields do not change your verified sign-in methods.`}</p>
    {JSON.stringify(draft) !== JSON.stringify(profile) || save.isPending ? <SettingsActions pending={save.isPending} onSave={() => save.mutate()} onDiscard={() => { setDraft(profile); save.reset(); }} /> : null}
    {save.error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
    {save.isSuccess ? <p role="status" className="text-sm text-success-ink">{t`Profile saved.`}</p> : null}
  </form>;
}

export function MemberAccountProfile({ makerspaceId }: { makerspaceId: number }) {
  const profile = useQuery({ queryKey: [...accountKey(makerspaceId), "profile"], queryFn: () => ownProfile(makerspaceId), retry: false });
  // Rendered inside the account page's Profile settings section, which owns the card and the heading.
  return <><QueryErrors queries={[profile]} />{<div className="grid min-w-0 gap-3">
    {profile.isLoading ? <LogoLoader label={t`Loading profile…`} size={48} className="min-h-16 py-3" /> : null}
    
    {profile.data ? <ProfileForm key={JSON.stringify(profile.data)} makerspaceId={makerspaceId} profile={profile.data} /> : null}
  </div>}</>;
}
