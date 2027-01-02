import { QueryErrors } from "../../components/ui/QueryErrors";
import { t } from "@lingui/core/macro";
import { ErrorText, SettingsActions, SettingsRow } from "../../components/ui";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { accountKey, editProfile, ownProfile, type AccountProfile } from "./memberAccountApi";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { getSessionOwner } from "../../lib/api/sessionTokens";
import { useStatusAnnouncement } from "../../components/ui/EmptyState";
import { LogoLoader } from "../../components/LogoLoader";

function ProfileForm({ makerspaceId, profile }: { makerspaceId: number; profile: AccountProfile }) {
  const [edits, setEdits] = useState<Partial<AccountProfile>>({});
  const draft = { ...profile, ...edits };
  const client = useQueryClient();
  const submitting = useRef(false);
  const save = useMutation({ mutationFn: () => editProfile(makerspaceId, draft),
    onSuccess: async saved => {
      client.setQueryData([...accountKey(makerspaceId), "profile"], saved);
      setEdits({});
      await client.invalidateQueries({ queryKey: ["member"] });
    },
    onSettled: () => { submitting.current = false; } });
  const limits = { display_name: 200, first_name: 150, last_name: 150, phone: 32 };
  const labels = { display_name: t`Display name`, first_name: t`First name`, last_name: t`Last name`, phone: t`Contact phone` };
  const submit = () => {
    if (submitting.current || JSON.stringify(draft) === JSON.stringify(profile)) return;
    submitting.current = true;
    save.mutate();
  };
  const savedMessage = save.isSuccess ? t`Profile saved.` : undefined;
  const role = useStatusAnnouncement(savedMessage);
  const errors = placeFieldErrors(save.error, Object.keys(labels));
  return <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); submit(); }}>
    {(Object.keys(labels) as (keyof AccountProfile)[]).map(name => <SettingsRow key={name} label={labels[name]} htmlFor={`account-${name}`}>
      <input id={`account-${name}`} className="desk-input w-full" maxLength={limits[name]} value={draft[name]} disabled={save.isPending}
        aria-invalid={errors.on(name) ? true : undefined} aria-describedby={errors.on(name) ? `account-${name}-error` : undefined}
        onChange={event => { setEdits({ ...edits, [name]: event.target.value }); save.reset(); }} />
      {errors.on(name) ? <p id={`account-${name}-error`} className="text-sm text-danger">{errors.on(name)}</p> : null}
    </SettingsRow>)}
    <p className="text-sm text-muted">{t`These contact fields do not change your verified sign-in methods.`}</p>
    {JSON.stringify(draft) !== JSON.stringify(profile) || save.isPending ? <SettingsActions pending={save.isPending} onSave={submit} onDiscard={() => { setEdits({}); save.reset(); }} /> : null}
    {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) ? submit : undefined} /> : null}
    {savedMessage ? <p role={role} className="text-sm text-success-ink">{savedMessage}</p> : null}
  </form>;
}

export function MemberAccountProfile({ makerspaceId }: { makerspaceId: number }) {
  const profile = useQuery({ queryKey: [...accountKey(makerspaceId), "profile"], queryFn: () => ownProfile(makerspaceId), retry: false });
  // Rendered inside the account page's Profile settings section, which owns the card and the heading.
  return <><QueryErrors queries={[profile]} />{<div className="grid min-w-0 gap-3">
    {profile.isLoading ? <LogoLoader label={t`Loading profile…`} size={48} className="min-h-16 py-3" /> : null}
    
    {profile.data ? <ProfileForm key={`${makerspaceId}/${getSessionOwner("person")}`} makerspaceId={makerspaceId} profile={profile.data} /> : null}
  </div>}</>;
}
