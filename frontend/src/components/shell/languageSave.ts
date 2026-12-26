// Saving a language choice to the signed-in account, and then applying it (screens-06-r2 F2).
//
// Applying another language reloads the page, so the save comes first and a problem is told after the reload.
// Saves run one after the other: of two quick choices only the last one is applied, and it is also sent last.
import { t } from "@lingui/core/macro";
import type { LocaleCode } from "../../generated/locales";
import { activeLocale, canonicalLocale, keepLocaleForNextLoad, setExplicitLocale } from "../../lib/i18n";
import { readSession, removeSession, writeSession } from "../../lib/safeStorage";
import { leaveThen, resumeUnsavedWork } from "../../lib/unsavedWork";
import { dismissToast, toast } from "../ui/toastStore";

export type SaveLanguage = (code: LocaleCode | null) => Promise<unknown>;
type Choice = { code: LocaleCode | null };
type Problem = "failed" | "slow";

/** The longest a choice waits for the account to be saved before it applies anyway. */
const SAVE_WAIT_MS = 3000;
const NOTICE_KEY = "spaceworks.locale.unsaved";
const listeners = new Set<() => void>();
let wanted: Choice | null = null;
/** The choice whose texts are being downloaded. */
let loading: Choice | null = null;

function setWanted(next: Choice | null) {
  wanted = next;
  listeners.forEach((listener) => listener());
}

/** The choice being saved or downloaded now, for `useSyncExternalStore`. */
export const savingLanguage = () => wanted ?? loading;
export function onSavingLanguage(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

async function saveInTime(code: LocaleCode | null, save: SaveLanguage): Promise<Problem | null> {
  let timer = 0;
  try {
    return await Promise.race([
      save(code).then(() => null),
      new Promise<Problem>((resolve) => { timer = window.setTimeout(() => resolve("slow"), SAVE_WAIT_MS); }),
    ]);
  } catch {
    return "failed";
  } finally {
    window.clearTimeout(timer);
  }
}

function problemText({ code }: Choice, problem: Problem) {
  if (code === null) return problem === "failed"
    ? t`The space's default could not be saved to your account, so your language stays as it is.`
    : t`Saving to your account is taking too long, so your language stays as it is for now.`;
  return problem === "failed"
    ? t`Your language could not be saved to your account. It still applies in this browser.`
    : t`Saving to your account took too long, so emails may still use your old language. The new one applies in this browser.`;
}

function tell(choice: Choice, problem: Problem, save: SaveLanguage) {
  const id = toast(problemText(choice, problem), { tone: "error", action: { label: t`Try again`, onClick: () => {
    dismissToast(id);
    void chooseLanguage(choice.code, save).then((saved) => { if (saved) toast(t`Your language is saved to your account.`); });
  } } });
}

export const languageLeaveText = () => t`Changing the language reloads this page. Your unsaved changes will be lost.`;

/** Applies a choice, which downloads its texts first. When that fails the language stays, and this says so. */
export async function applyLanguage(code: LocaleCode | null): Promise<boolean> {
  const mine = { code };
  const show = (choice: Choice | null) => { loading = choice; listeners.forEach((listener) => listener()); };
  show(mine);
  const applied = await setExplicitLocale(code);
  if (loading === mine) show(null);
  if (applied) return true;
  resumeUnsavedWork(); // The page is not drawn anew, so typed text counts again.
  toast(t`This language could not be loaded, so your language stays as it is. Check your connection and choose it again.`, { tone: "error" });
  return false;
}

/** Saves the choice, then applies it. "Use the space's default" (null) applies only once the account has it. */
export async function chooseLanguage(code: LocaleCode | null, save: SaveLanguage): Promise<boolean> {
  const alreadySaving = wanted !== null;
  setWanted({ code });
  if (alreadySaving) return false; // The running save picks up the newest choice.
  let choice: Choice;
  let problem: Problem | null;
  let slow = false;
  do {
    choice = wanted!;
    problem = await saveInTime(choice.code, save);
    slow ||= problem === "slow";
  } while (wanted !== choice);
  setWanted(null);
  // An earlier save that is still on its way may arrive after this one.
  problem ??= slow ? "slow" : null;
  const told = problem;
  const reloads = choice.code !== null && choice.code !== activeLocale();
  if (told && !reloads) tell(choice, told, save);
  if (choice.code !== null || !told) leaveThen(() => {
    // Only a page that really reloads keeps the note: after "Keep editing" it would be told much later (screens-06-r3 F5).
    if (told && reloads) writeSession(NOTICE_KEY, JSON.stringify({ code: choice.code, problem: told }));
    void applyLanguage(choice.code).then((applied) => {
      if (!applied) removeSession(NOTICE_KEY);
      if (!applied && told && reloads) tell(choice, told, save);
    });
  }, { message: languageLeaveText(), stay: () => {
    keepLocaleForNextLoad(choice.code);
    toast(t`Your new language applies the next time this page loads.`);
    if (told && reloads) tell(choice, told, save);
  } });
  else resumeUnsavedWork(); // The language stays, and so does the form.
  return problem === null;
}

/** After the reload: says once that the last choice may not be on the account. */
export function tellUnsavedLanguage(save: SaveLanguage) {
  const raw = readSession(NOTICE_KEY);
  if (!raw) return;
  removeSession(NOTICE_KEY);
  try {
    const kept = JSON.parse(raw) as { code?: unknown; problem?: unknown };
    const code = canonicalLocale(kept.code);
    if (code) tell({ code }, kept.problem === "failed" ? "failed" : "slow", save);
  } catch {
    // Not written by this file: nothing to say.
  }
}
