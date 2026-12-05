import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api";

/** Every message the server sent for a refused write (field errors included), else the error's own text. */
export function errorText(error: unknown): string {
  if (error instanceof StructuredApiError) {
    // `code`, `limit`, `module` and `feature` describe the refusal for code, not for people (UIUX-AUDIT-1.0.0 UX-A).
    const parts = Object.entries(error.body).filter(([key]) => !["code", "limit", "module", "feature", "capability"].includes(key)).flatMap(([, value]) => {
      if (typeof value === "string") return [value];
      if (Array.isArray(value)) return value.filter((item): item is string => typeof item === "string");
      if (value && typeof value === "object") return Object.values(value).flatMap(inner => (Array.isArray(inner) ? inner : [inner]).filter((item): item is string => typeof item === "string"));
      return [];
    });
    if (parts.length) return parts.join(" ");
  }
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}
