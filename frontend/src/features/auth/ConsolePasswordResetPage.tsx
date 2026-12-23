import { useParams, useSearchParams } from "react-router-dom";
import { useTenant } from "../../lib/tenant";
import { NotFoundPage } from "../NotFoundPage";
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
  // Legacy uid/token bearer links are never honoured on a console route. The platform recovery
  // email links here with its code, so that flow opens on the code step; "Forgot password?" adds step=request.
  return <PasswordRecoveryFlow key={`${recoveryContext?.context ?? "person"}:${slug}`} recoveryContext={recoveryContext}
    signInHref={signInHref}
    initialStep={!platform || params.get("step") === "request" ? "request" : "confirm"} />;
}
