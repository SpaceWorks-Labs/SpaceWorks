import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/** line-web-03-r2 F2 (P4-F1 class, decision 2101): single mode resolves its bootstrap in one App-level
 *  gate (`App.tsx`: loading, then error with Retry, then routes), and central `/m/:slug` pages read
 *  `error` from `useTenantBootstrap`. A page that computes its bootstrap error from the tenant mode
 *  (`error: tenant.mode === "central" ? q.error : null`) or forces `error: null` next to a bootstrap
 *  read hides a failure the user can never retry. This guard fails on that shape in feature code. */
const SRC = join(__dirname, "..");

/** Files owned by another lane right now; each entry must still carry a shim, so the list only shrinks. */
const PENDING_OTHER_LANE: string[] = [];

// `[{,]` anchors an object field, so a ternary's `? a.error : null` is not read as `error: null`.
const SHIMS: RegExp[] = [
  // An error field whose value depends on the tenant mode.
  /[{,]\s*(error|isError)\s*:\s*[^,}\n]*\btenant\??\.mode\b/,
  // A bootstrap error forced off next to a tenant or bootstrap read.
  /[{,]\s*(error|isError)\s*:\s*(null|false|undefined)\b[^\n]*\b(tenant\??\.mode|[bB]ootstrap)/,
  /\b(tenant\??\.mode|[bB]ootstrap)[^\n]*[{,]\s*(error|isError)\s*:\s*(null|false|undefined)\b/,
  // A ternary on the tenant mode that yields no error for one branch of a bootstrap error.
  /\btenant\??\.mode\s*[!=]==\s*"(single|central)"\s*\?\s*(null|false|undefined)\s*:\s*\w*[bB]ootstrap\w*\??\.(error|isError)\b/,
  /\btenant\??\.mode\s*[!=]==\s*"(single|central)"\s*\?\s*\w*[bB]ootstrap\w*\??\.(error|isError)\s*:\s*(null|false|undefined)\b/,
];

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!/^(generated|locales|test|__tests__|__conditions__|node_modules)$/.test(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$|\.stories\./.test(entry.name)) out.push(full);
  }
  return out;
}

const shimLines = (text: string) => text.split("\n").flatMap((line, index) =>
  SHIMS.some(shim => shim.test(line)) ? [index + 1] : []);

function findings() {
  return sources(SRC).flatMap(file => {
    const lines = shimLines(readFileSync(file, "utf8"));
    return lines.length ? [{ file: relative(SRC, file).replaceAll("\\", "/"), lines }] : [];
  });
}

/** line-web-03-r3 F7: every `useTenantBootstrap(` caller reads the query's `error` (or `isError`), so a central
 *  `/m/:slug` page that failed to load says so with Retry. A consumer that degrades silently by design is listed
 *  here with the reason; a new caller must either read the error or be added with one. */
const SILENT_BOOTSTRAP_READERS: Record<string, string> = {
  "components/WebTelemetry.tsx": "Telemetry only: a failure must never block or decorate a page.",
  "features/help/PageHelp.tsx": "A help link beside a page; it hides itself while the space is unknown.",
  "features/machine-event-use/BookingEventPicker.tsx": "An optional event picker inside a form; it degrades to no events.",
  "features/members/calendarFeeds/MemberCalendarLinks.tsx": "Optional calendar links; hidden while the space is unknown.",
  "features/staff/SpaceScope.tsx": "The staff shell's space scope; the console shows its own load errors.",
  "lib/charges.ts": "A charge-switch read; each caller shows its own errors.",
  "features/events/hackathonSubmissions/ProgrammeCharges.tsx": "A payments flag inside a programme page that shows its own errors.",
  "features/events/programme/ProgrammeDelight.tsx": "Decorative effects; there is nothing to retry.",
  "features/inventory/PublicRequestPanel.tsx": "The geofence flag for the check-in sheet; the inventory page reports the failure.",
  // Chrome and branding only: the page's own query fails the same way and shows its error with Retry.
  "features/bookings/PublicBookingsPage.tsx": "Branding only; the spaces query shows failures with Retry.",
  "features/bookings/PublicBookingResourcePage.tsx": "Branding only; the resource query shows failures with Retry.",
  "features/events/PublicWebsiteDetailPage.tsx": "Branding only; the detail query shows failures with Retry.",
  "features/inventory/PublicEventDetailPage.tsx": "Branding only; the event query shows failures with Retry.",
  "features/inventory/PublicEventFeedbackPage.tsx": "Branding only; the feedback form query shows its failure.",
  "features/inventory/PublicInventoryPage.tsx": "Branding only; the inventory query shows failures with Retry.",
  "features/stats/PublicStatsTvPage.tsx": "Branding only; the stats query shows failures with Retry.",
};

/** Names bound to `useTenantBootstrap(` whose `.error` / `.isError` the file never reads; a destructuring
 *  that takes neither key (reported as its pattern), and a call bound to nothing (`"<unbound>"`), are
 *  reported too, so `const { data } = useTenantBootstrap(...)` cannot slip past (line-web-03-r4 F3). */
function unreadBootstrapErrors(text: string): string[] {
  const named = [...text.matchAll(/\b(?:const|let|var)\s+(\w+)\s*=\s*useTenantBootstrap\(/g)];
  const destructured = [...text.matchAll(/\b(?:const|let|var)\s*\{([^}]*)\}\s*=\s*useTenantBootstrap\(/g)];
  const definitions = text.match(/\bfunction\s+useTenantBootstrap\(/g)?.length ?? 0;
  const calls = text.match(/\buseTenantBootstrap\(/g)?.length ?? 0;
  const unbound = calls - named.length - destructured.length - definitions;
  return [
    ...named.map(match => match[1]).filter(name => !new RegExp(`\\b${name}\\??\\.(error|isError)\\b`).test(text)),
    ...destructured.filter(match => !/\b(error|isError)\b/.test(match[1])).map(match => `{${match[1].trim()}}`),
    ...(unbound > 0 ? ["<unbound>"] : []),
  ];
}

function silentReaders() {
  return sources(SRC).flatMap(file => {
    const text = readFileSync(file, "utf8");
    return text.includes("useTenantBootstrap(") && unreadBootstrapErrors(text).length
      ? [relative(SRC, file).replaceAll("\\", "/")] : [];
  });
}

describe("bootstrap error readers", () => {
  it("recognises a bound bootstrap whose error is never read", () => {
    expect(unreadBootstrapErrors(`const bootstrapQuery = useTenantBootstrap(slug, central);\nconst name = bootstrapQuery.data?.name;`)).toEqual(["bootstrapQuery"]);
    expect(unreadBootstrapErrors(`const q = useTenantBootstrap(slug, central);\nif (q.error) return null;`)).toEqual([]);
    expect(unreadBootstrapErrors(`const q = useTenantBootstrap(slug, central);\nconst failed = q?.isError;`)).toEqual([]);
  });

  it("recognises a destructured or unbound bootstrap whose error is never read", () => {
    expect(unreadBootstrapErrors(`const { data } = useTenantBootstrap(slug, central);`)).toEqual(["{data}"]);
    expect(unreadBootstrapErrors(`const { data, error } = useTenantBootstrap(slug, central);`)).toEqual([]);
    expect(unreadBootstrapErrors(`const { data, isError: failed } = useTenantBootstrap(slug, central);`)).toEqual([]);
    expect(unreadBootstrapErrors(`return useTenantBootstrap(slug).data;`)).toEqual(["<unbound>"]);
    expect(unreadBootstrapErrors(`export function useTenantBootstrap(slug: string, enabled = true) {`)).toEqual([]);
  });

  it("finds every page-level consumer reading the error, outside the listed silent readers", () => {
    expect(silentReaders().filter(file => !(file in SILENT_BOOTSTRAP_READERS))).toEqual([]);
  });

  it("keeps the silent list honest: every listed file still exists and still ignores the error", () => {
    const silent = new Set(silentReaders());
    expect(Object.keys(SILENT_BOOTSTRAP_READERS).filter(file => !silent.has(file))).toEqual([]);
  });
});

describe("single-mode bootstrap error shims", () => {
  it("recognises the shapes it guards against and leaves honest error reads alone", () => {
    expect(shimLines(`  return { slug, error: tenant.mode === "central" ? bootstrapQuery.error : null };`)).toEqual([1]);
    expect(shimLines(`  const failure = tenant.mode === "single" ? null : bootstrapQuery.error;`)).toEqual([1]);
    expect(shimLines(`  return { bootstrap: tenant.bootstrap, error: null };`)).toEqual([1]);
    expect(shimLines(`  return { slug: space, bootstrap, error: bootstrapQuery.error };`)).toEqual([]);
    expect(shimLines(`  const bootstrapFailure = tenant.mode === "single" ? tenant.error : bootstrapQuery.error;`)).toEqual([]);
    expect(shimLines(`  const [state, setState] = useState({ busy: false, error: null });`)).toEqual([]);
    expect(shimLines(`  const error = bootstrap.error ?? (!unauthenticated ? memberships.error : null);`)).toEqual([]);
  });

  it("finds no shim outside the other lane's pending files", () => {
    expect(findings().filter(({ file }) => !PENDING_OTHER_LANE.includes(file))).toEqual([]);
  });

  it("keeps the pending list honest: every listed file still carries a shim", () => {
    const flagged = new Set(findings().map(({ file }) => file));
    expect(PENDING_OTHER_LANE.filter(file => !flagged.has(file))).toEqual([]);
  });
});
