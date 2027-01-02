// Every check on a design, worked out once: the Checks panel, the File menu, the badge and the status line all read this
// list, so none of them can say "all checks passed" while another shows a problem (screens-06 F11).
import type { CardDocument, CardDomain } from "./cardTypes";
import { preflight, type Issue, type Severity } from "./preflight";
import { preflightChecks } from "./studioRegistry/inspector";

const ORDER: Record<Severity, number> = { error: 0, warn: 1, info: 2 };

export function designIssues(document: CardDocument, domain: CardDomain, assetColours: Record<string, string> = {}): Issue[] {
  return [...preflight(document, domain, assetColours), ...preflightChecks().flatMap((check) => check(document, { assetColours }))]
    .sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
}
