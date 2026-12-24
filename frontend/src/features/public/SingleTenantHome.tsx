import { Navigate, useLocation, useParams } from "react-router-dom";
import { useTenant } from "../../lib/tenant";
import { NotFoundPage } from "../NotFoundPage";
import { RouteFallback } from "./FamilyHome";

/**
 * Directory cards, old links and bookmarks use central URLs (`/m/<slug>/…`). A bound frontend admits only its own
 * space's prefix and opens the same page without it (screens-06 F2).
 */
export function SingleTenantHome() {
  const tenant = useTenant();
  const { slug } = useParams();
  const { pathname, search, hash } = useLocation();
  // Every slash after the slug goes too: "/m/lab//other.example" must not become an address on another site.
  if (tenant.loading) return <RouteFallback />;
  return slug === tenant.slug ? <Navigate replace to={`${pathname.replace(/^\/m\/[^/]+\/*/, "/")}${search}${hash}`} /> : <NotFoundPage />;
}
