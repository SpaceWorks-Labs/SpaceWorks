import { t } from "@lingui/core/macro";
import { SettingsLayout } from "../../components/layouts";
import { sessionUnknownState, useSessionCheck } from "../auth/sessionCheck";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { GlobalProfileEditor } from "./edit/GlobalProfileEditor";
import { useOwnProfile } from "./edit/profileEditApi";

/** /member/profile: the account-level profile editor, reachable without picking a makerspace first. */
export function MemberProfilePage() {
  const [session, setSession] = useSessionCheck("person");
  if (session === "out") return <MemberAuthPanel eyebrow={t`Your profile`} onAuthenticated={() => setSession("in")}
    context={<p className="text-sm text-muted">{t`Sign in to edit your profile.`}</p>} />;
  return <SettingsLayout state={session === "unknown" ? sessionUnknownState(() => setSession("checking")) : { status: session === "checking" ? "loading" : "ready" }}
    header={{ title: t`Your profile`, eyebrow: t`Member area`, subtitle: t`One profile for your whole account, shown across every space you belong to.`,
      secondary: { label: t`Back to member area`, href: "/member" } }}
    sections={[{ id: "profile", rows: session === "in" ? <><GlobalProfileEditor /><ProfileLinkHint /></> : null }]} />;
}

function ProfileLinkHint() {
  const profile = useOwnProfile();
  if (!profile.data) return null;
  const href = profile.data.handle ? `/${profile.data.handle}` : `/profiles/by-account/${profile.data.account_id}`;
  return <p className="mt-5 text-sm text-muted"><a className="font-semibold text-accent-ink underline-offset-2 hover:underline" href={href}>{t`View your profile as others see it`}</a></p>;
}
