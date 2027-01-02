import { t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { CenteredCardLayout } from "../../components/layouts";
import { SupportContact } from "../../components/SupportContact";
import { bootstrapTenant } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { sessionUnknownState, useSessionCheck } from "../auth/sessionCheck";
import { MemberAccountExports } from "./MemberAccountExports";
import { ErasureRequest } from "./MemberAccountLifecycle";
import { MemberAuthPanel } from "./MemberAuthPanel";
import { hasClaimSession } from "./MemberClaimSession";

/**
 * Decision 2362: a restricted, suspended or former member opens a copy of their data here, or asks for one, and withdraws an
 * erasure request (decision 2364). It needs
 * the signed-in account only, and shows nothing else of the space. The export-ready message links here.
 */
export function OwnDataPage() {
  const { slug = "" } = useParams();
  const client = useQueryClient();
  const [session, setSession] = useSessionCheck("person");
  const bootstrap = useQuery({ queryKey: ["member", slug, "bootstrap"], queryFn: () => bootstrapTenant({ slug: slug || undefined }), retry: false });
  const space = bootstrap.data;
  const primary = { label: t`Member area`, href: slug ? `/m/${encodeURIComponent(slug)}/member` : "/member" };
  const title = t`Your data`;
  if (session === "unknown") return <CenteredCardLayout title={title} body={null} primary={primary} state={sessionUnknownState(() => setSession("checking"))} />;
  if (session === "out") return <MemberAuthPanel makerspaceSlug={slug}
    tenantBrand={space ? { name: space.branding?.display_name || space.makerspace.name, logo: space.branding?.logo_url || space.makerspace.logo_url || undefined } : undefined}
    onAuthenticated={() => { client.removeQueries({ queryKey: ["member", "account"] }); setSession("in"); }} />;
  const state = session === "checking" || bootstrap.isPending ? { status: "loading" as const }
    : bootstrap.error ? { status: "error" as const, error: bootstrap.error.message, onRetry: isRetryable(bootstrap.error) ? () => void bootstrap.refetch() : undefined }
    : { status: "ready" as const };
  return <CenteredCardLayout title={title} width={480} primary={primary} state={state}
    body={space ? space.branding?.display_name || space.makerspace.name : null}
    content={!space ? null : hasClaimSession() ? <p>{t`Sign in with a full account to manage profile, sessions or exports.`}</p>
      : <div className="grid gap-8">
        <MemberAccountExports makerspaceId={space.makerspace.id} canRequest={Boolean(space.features?.includes("membership.self_export"))} />
        {space.features?.includes("membership.erasure") ? <section aria-label={t`Erasure requests`} className="grid gap-3">
          <h2 className="title-section">{t`Erasure requests`}</h2><ErasureRequest makerspaceId={space.makerspace.id} canAsk={false} /></section> : null}
      </div>}
    footer={<SupportContact branding={space?.branding} />} />;
}
