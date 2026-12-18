import { useParams, useSearchParams } from "react-router-dom";
import { useTenant } from "../../lib/tenant";
import { NotFoundPage } from "../NotFoundPage";
import { LegacyPasswordResetForm } from "./LegacyPasswordResetForm";
import { PasswordRecoveryFlow } from "./PasswordRecoveryFlow";

/** Recovery is a signed-out route: never restore a session or mount the staff console. */
export function ConsolePasswordResetPage() {
  const tenant = useTenant();
  const { slug: routeSlug } = useParams();
  const [params] = useSearchParams();
  const platform = !routeSlug && (params.get("context") === "platform" || tenant.mode === "central");
  if (tenant.mode === "single" && routeSlug && routeSlug !== tenant.slug) return <NotFoundPage />;
  const slug = routeSlug || tenant.slug;
  // Staff are people now (release 2): a space's console resets the person's password.
  const recoveryContext = platform ? { context: "platform" as const } : undefined;
  const signInHref = platform ? "/admin?context=platform" : tenant.mode === "single" ? "/admin" : `/m/${encodeURIComponent(slug)}/admin`;
  const uid = params.get("uid");
  const token = params.get("token");
  if (!platform && uid && token) return <LegacyPasswordResetForm uid={uid} token={token} signInHref={signInHref} />;
  return <PasswordRecoveryFlow key={`${recoveryContext?.context ?? "person"}:${slug}`} recoveryContext={recoveryContext}
    signInHref={signInHref} />;
}
