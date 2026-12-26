// The one locale runtime (phase 8 i18n): which language the app renders in, where that
// choice came from, and the headers that tell the API.
//
// Precedence, highest first: a valid `?lang=` on the URL or a stored in-app choice
// (`explicit`), the signed-in account's preference (`user`), the tenant bootstrap default
// (`makerspace`), then `en` (`system`). Only an explicit choice is ever sent as
// `X-SpaceWorks-Locale`; the effective locale always travels as `Accept-Language`.
//
// This module activates English when it is first imported. Every page entry then calls `startLocale()`, which
// loads the one catalogue its start language needs, and imports the app only after that. Copy evaluated at
// module load (labels in a constant) keeps the locale it loaded in; a change of effective locale therefore
// reloads the page once, and the last effective locale is remembered so the next load starts in it.
// `reloadMay` prevents a reload loop.
//
// English, the source locale, ships no catalogue: the macros keep each message beside its
// id (vite.config.ts `descriptorFields: "message"`), so English renders from the code that is
// already in each lazy chunk, compiled once per message. Any other locale's compiled
// catalogue (German: 590 kB gzip) is a chunk of its own that only its readers download (decision 2372). One that
// cannot be loaded is skipped, so the page is in English and not blank, and the next load tries again. A text
// without a translation shows in English.
import { i18n, type Messages } from "@lingui/core";
import { compileMessage } from "@lingui/message-utils/compileMessage";
import { SUPPORTED_LOCALES, SYSTEM_LOCALE, type LocaleCode } from "../generated/locales";
import { readSession, readStorage, removeStorage, writeSession, writeStorage } from "./safeStorage";

export type LocaleSource = "explicit" | "user" | "makerspace" | "system";

const CATALOGS = import.meta.glob<{ messages: Messages }>(
  ["../locales/*/messages.po", "!../locales/en/messages.po"],
);
/** The longest a page waits for its language before it goes on in English. */
const CATALOGUE_WAIT_MS = 15_000;
const EXPLICIT_KEY = "spaceworks.locale";
const EFFECTIVE_KEY = "spaceworks.locale.effective";
/** "user" when the remembered locale was the account's: the space's default, which answers first, must not undo it. */
const EFFECTIVE_SOURCE_KEY = "spaceworks.locale.effective-source";
const RELOADED_KEY = "spaceworks.locale.reloaded-at";
const RELOAD_PAUSE_MS = 10_000;
const CODES: readonly string[] = SUPPORTED_LOCALES.map((locale) => locale.code);

/** The registry code for a case/underscore/region variant, else null (mirrors the backend). */
export function canonicalLocale(value: unknown): LocaleCode | null {
  if (typeof value !== "string") return null;
  const candidate = value.trim().replace(/_/g, "-").toLowerCase();
  if (!/^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/.test(candidate)) return null;
  if (CODES.includes(candidate)) return candidate as LocaleCode;
  const base = candidate.split("-")[0];
  return CODES.includes(base) ? (base as LocaleCode) : null;
}

function urlLocale(): LocaleCode | null {
  try {
    return canonicalLocale(new URLSearchParams(window.location.search).get("lang"));
  } catch {
    return null;
  }
}

let explicit: LocaleCode | null = urlLocale() ?? canonicalLocale(readStorage(EXPLICIT_KEY));
if (explicit && urlLocale()) writeStorage(EXPLICIT_KEY, explicit);
let userLocale: LocaleCode | null = readStorage(EFFECTIVE_SOURCE_KEY) === "user" ? canonicalLocale(readStorage(EFFECTIVE_KEY)) : null;
let makerspaceLocale: LocaleCode | null = null;
const listeners = new Set<() => void>();

/** Languages whose texts this page has, and those it tried in vain. */
const ready = new Set<LocaleCode>([SYSTEM_LOCALE]);
const unavailable = new Set<LocaleCode>();
const usable = (code: LocaleCode | null): code is LocaleCode => code !== null && !unavailable.has(code);

function resolveLocale(): { code: LocaleCode; source: LocaleSource } {
  if (usable(explicit)) return { code: explicit, source: "explicit" };
  if (usable(userLocale)) return { code: userLocale, source: "user" };
  if (usable(makerspaceLocale)) return { code: makerspaceLocale, source: "makerspace" };
  return { code: SYSTEM_LOCALE, source: "system" };
}

let current = resolveLocale();
/** The language this page started in: labels fixed at module load are in it. */
let startup: LocaleCode = SYSTEM_LOCALE;
const compiled = new Map<string, ReturnType<typeof compileMessage>>();
i18n.setMessagesCompiler((message) => {
  let result = compiled.get(message);
  if (result === undefined) compiled.set(message, (result = compileMessage(message)));
  return result;
});

for (const code of CODES as LocaleCode[]) i18n.load(code, {});
i18n.activate(startup);
applyDocumentLocale(startup);

/** Loads a language's texts once. False when they cannot be had now (offline, an old page after an update). */
async function loadCatalogue(code: LocaleCode): Promise<boolean> {
  if (ready.has(code)) return true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    const loading = CATALOGS[`../locales/${code}/messages.po`]?.();
    const late = new Promise<never>((_resolve, reject) => { timer = setTimeout(() => reject(new Error("late")), CATALOGUE_WAIT_MS); });
    if (loading) i18n.load(code, (await Promise.race([loading, late])).messages);
    ready.add(code);
    unavailable.delete(code);
    return true;
  } catch {
    unavailable.add(code);
    return false;
  } finally {
    clearTimeout(timer);
  }
}

/**
 * For a page's entry file: resolves when the texts of the start language are active. Import the app after it, so that
 * labels fixed at module load are in that language too. Never rejects.
 */
export async function startLocale(): Promise<void> {
  // Before session/bootstrap data arrives, start in the last effective locale.
  const wanted = explicit ?? canonicalLocale(readStorage(EFFECTIVE_KEY)) ?? SYSTEM_LOCALE;
  if (!await loadCatalogue(wanted)) current = resolveLocale();
  else startup = wanted;
  i18n.activate(startup);
  applyDocumentLocale(startup);
}

/** `<html lang dir>` follows the rendered language, so screen readers pronounce it correctly (WCAG 3.1.1). */
function applyDocumentLocale(code: LocaleCode) {
  if (typeof document === "undefined") return;
  document.documentElement.lang = code;
  document.documentElement.dir = new Set(["ar", "fa", "he", "ur"]).has(code.split("-")[0]) ? "rtl" : "ltr";
}

/**
 * Reload only when the next load is sure to start in the new locale (screens-07 r2 F10). With storage blocked or full it
 * would start in the old one and reload for ever, so the page stays and a few labels keep the old language. The same
 * goes for two answers that keep disagreeing: at most one automatic reload in ten seconds. A person's own choice is
 * read before everything else at the next load, so it cannot loop.
 */
function reloadMay(next: { code: LocaleCode; source: LocaleSource }): boolean {
  if (readStorage(next.source === "explicit" ? EXPLICIT_KEY : EFFECTIVE_KEY) !== next.code) return false;
  if (next.source === "explicit") return true;
  const since = Date.now() - Number(readSession(RELOADED_KEY) ?? 0);
  if (since >= 0 && since < RELOAD_PAUSE_MS) return false;
  return writeSession(RELOADED_KEY, String(Date.now()));
}

let latestChange = 0;

function recompute() {
  const next = resolveLocale();
  const change = ++latestChange;
  if (!ready.has(next.code)) {
    // The page keeps its language until the new one is here; without it, the next candidate counts.
    void loadCatalogue(next.code).then(() => { if (change === latestChange) recompute(); });
    return;
  }
  const changed = next.code !== current.code || next.source !== current.source;
  current = next;
  if (!changed) return;
  writeStorage(EFFECTIVE_KEY, next.code);
  writeStorage(EFFECTIVE_SOURCE_KEY, next.source);
  if (next.code !== i18n.locale) {
    i18n.activate(next.code);
    applyDocumentLocale(next.code);
    if (next.code !== startup && typeof window !== "undefined" && import.meta.env.MODE !== "test" && reloadMay(next)) window.location.reload();
  }
  listeners.forEach((listener) => listener());
}

export const activeLocale = (): LocaleCode => current.code;
export const localeSource = (): LocaleSource => current.source;
export const explicitLocale = (): LocaleCode | null => explicit;

/** Subscribe to effective-locale changes; returns the unsubscribe function. */
export function onLocaleChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

let latestChoice = 0;

/**
 * A deliberate in-app choice (`null` clears it and drops `?lang=` from the URL). Its texts are loaded first; when they
 * cannot be, the answer is false and nothing has changed.
 */
export async function setExplicitLocale(code: string | null): Promise<boolean> {
  const next = code === null ? null : canonicalLocale(code);
  if (code !== null && next === null) return true;
  const choice = ++latestChoice;
  if (next && !ready.has(next)) {
    const loaded = await loadCatalogue(next);
    if (choice !== latestChoice) return true; // A newer choice counts.
    if (!loaded) return false;
  }
  explicit = next;
  if (next) {
    writeStorage(EXPLICIT_KEY, next);
  } else {
    removeStorage(EXPLICIT_KEY);
    try {
      const url = new URL(window.location.href);
      if (url.searchParams.has("lang")) {
        url.searchParams.delete("lang");
        window.history.replaceState(window.history.state, "", url.toString());
      }
    } catch {
      // A sandboxed or detached window has no history to edit.
    }
  }
  recompute();
  return true;
}

/** The choice of someone who wants to finish typing first: this page keeps its language, the next load has the new one. */
export function keepLocaleForNextLoad(code: LocaleCode | null) {
  if (code) writeStorage(EXPLICIT_KEY, code); else removeStorage(EXPLICIT_KEY);
}

/** Session hydration: the account's own preference (null follows the makerspace). */
export function setUserLocale(code: string | null | undefined) {
  userLocale = canonicalLocale(code);
  recompute();
}

/** Tenant bootstrap: the makerspace default. */
export function setMakerspaceLocale(code: string | null | undefined) {
  makerspaceLocale = canonicalLocale(code);
  recompute();
}

/** Headers for every SpaceWorks API request; never for signed object-storage URLs. */
export function localeHeaders(): Record<string, string> {
  const { code, source } = current;
  return source === "explicit" ? { "Accept-Language": code, "X-SpaceWorks-Locale": code } : { "Accept-Language": code };
}

/** Apply the validated locale headers AFTER the caller's own, so they cannot be forged. */
export function withLocaleHeaders(headers?: HeadersInit): Headers {
  const merged = new Headers(headers);
  merged.delete("X-SpaceWorks-Locale");
  for (const [name, value] of Object.entries(localeHeaders())) merged.set(name, value);
  return merged;
}

export { i18n };
