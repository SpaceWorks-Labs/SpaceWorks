import { t } from "@lingui/core/macro";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorBlock, SettingsActions, SettingsSection } from "../../../components/ui";
import { memberRequest } from "../../../lib/api";
import { isPublicLink } from "../../members/memberProfile/PublicContentFields";
import { ImageUploader } from "../../staff/ImageUploader";
import { ProfilePhotoPanel } from "../accountPhoto/ProfilePhotoPanel";
import type { AccountProfile } from "../accountProfileTypes";
import { ActivityFields } from "./ActivityFields";
import { AchievementsEditor } from "./AchievementsEditor";
import { draftToPatch, seedDraft, type ProfileDraft } from "./profileDraft";
import { ownProfileKey, useOwnProfile, usePatchProfile } from "./profileEditApi";
import { ProjectsFields } from "./ProjectsFields";
import { SkillsLinksFields } from "./SkillsLinksFields";
import { StatusAboutFields } from "./StatusAboutFields";
import { TimelineEditor } from "./TimelineEditor";
import { VisibilityPanel } from "./VisibilityPanel";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedChanges } from "../../events/stagedForms/UnsavedChanges";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";

const PROFILE_FIELDS = ["status", "status_note", "headline", "institution", "bio", "domains",
  "skills", "links", "interests", "languages", "github_username"] as const;

/** The text fields share one "Save changes" form; switches, handle, timeline and achievements save on their own. */
function ProfileForm({ profile }: { profile: AccountProfile }) {
  const client = useQueryClient();
  const patch = usePatchProfile();
  // An avatar upload refetches the profile; a form someone typed in keeps its text.
  const { value: draft, loaded, set: setDraft, saved, reset, edited: dirty } = useServerDraft<ProfileDraft>(seedDraft(profile));
  useUnsavedChanges(dirty);
  const edit = (changes: Partial<ProfileDraft>) => setDraft(current => ({ ...current, ...changes }));
  const errors = placeFieldErrors(patch.error, PROFILE_FIELDS);
  const badLink = draft.links.some(link => link.url.trim() !== "" && !isPublicLink(link.url.trim()));
  const save = () => patch.mutate(changedOnly(draftToPatch(draft), draftToPatch(loaded)), { onSuccess: answer => saved(draft, seedDraft(answer)) });
  return <div className="grid gap-5">
    <SettingsSection title={t`Photo`}>
      <div className="py-4"><ImageUploader request={memberRequest} endpoint="/member/profile/image" currentUrl={profile.avatar_url} label={t`Avatar`}
        onChanged={() => {
          void client.invalidateQueries({ queryKey: ownProfileKey });
          void client.invalidateQueries({ queryKey: ["member", "directory"] });
        }} /></div>
    </SettingsSection>
    <ProfilePhotoPanel />
    <StatusAboutFields draft={draft} onChange={edit} errorFor={errors.on} />
    <ProjectsFields selfId={profile.account_id} />
    <SkillsLinksFields draft={draft} onChange={edit} errorFor={errors.on} />
    <ActivityFields draft={draft} onChange={edit} githubVerified={Boolean(profile.github_verified)} savedGithub={profile.github_username ?? ""} githubError={errors.on("github_username")} />
    {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    {patch.isSuccess && !dirty ? <LiveStatus className="text-sm text-muted">{t`Profile saved.`}</LiveStatus> : null}
    {dirty || patch.isPending ? <SettingsActions pending={patch.isPending} disabled={badLink} onSave={save}
      onDiscard={() => { reset(); patch.reset(); }} /> : null}
  </div>;
}

/** The account-level profile editor: one profile per person, shown across every space. */
export function GlobalProfileEditor() {
  const profile = useOwnProfile();
  if (profile.isLoading) return <LogoLoader label={t`Loading your profile…`} size={48} className="min-h-48 py-3" />;
  if (profile.error || !profile.data) return <ErrorBlock error={isRetryable(profile.error) ? (new Error(profile.error instanceof Error ? profile.error.message : t`Unable to load your profile.`)) : profile.error} onRetry={isRetryable(profile.error) ? () => { void profile.refetch(); } : undefined} />;
  return <div className="grid gap-5">
    <VisibilityPanel profile={profile.data} />
    <ProfileForm profile={profile.data} />
    <TimelineEditor />
    <AchievementsEditor profile={profile.data} />
  </div>;
}
