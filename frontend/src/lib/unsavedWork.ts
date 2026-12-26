import { createContext, useContext, useEffect, useState } from "react";

/**
 * Who holds typed work that is not saved yet (decision 2270). Editors register here through `useUnsavedWork`; the one
 * question before leaving is asked by `LeaveGuard`, which sits beside the routes. Outside the app's own router (a test
 * with a plain `MemoryRouter`) only closing or reloading the tab asks, because nothing there can hold a move.
 */
/** A part of the screen that can go away by itself, such as a tab's panel. Portals keep it, because it is React context. */
export type UnsavedScope = { parent: UnsavedScope | null };
export const UnsavedScopeContext = createContext<UnsavedScope | null>(null);
type Editor = { scope: UnsavedScope | null; holds: () => boolean };
/** Every editor on screen that reported typed text; `released` ones no longer count (their session ended). */
const editors = new Set<Editor>();
const released = new Set<Editor>();
const listeners = new Set<() => void>();
const onUnload = (event: BeforeUnloadEvent) => { if (hasUnsavedWork() && !leaveAgreed()) { event.preventDefault(); event.returnValue = ""; } };

function changed() {
  // Attached only while something is unsaved: an idle page keeps the browser's fast Back.
  if (editors.size > released.size) window.addEventListener("beforeunload", onUnload);
  else window.removeEventListener("beforeunload", onUnload);
  listeners.forEach(listener => listener());
}
const inside = (scope: UnsavedScope | null, wanted: UnsavedScope): boolean =>
  scope !== null && (scope === wanted || inside(scope.parent, wanted));

/** Is anything typed and not saved, on the whole screen or only inside `scope`? */
export const hasUnsavedWork = (scope?: UnsavedScope) =>
  [...editors].some(editor => !released.has(editor) && (!scope || inside(editor.scope, scope)) && editor.holds());
export function subscribeUnsavedWork(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** Text typed after a session ended is new work: from then on the forms still on screen count again. */
const onTyping = () => resumeUnsavedWork();
/** Everything typed so far may be dropped without a question, because the session ended. */
export function releaseUnsavedWork() {
  if (!editors.size) return;
  editors.forEach(editor => released.add(editor));
  document.addEventListener("input", onTyping, true);
  changed();
}
/** The person signed in again (or types on): what is still on screen can be saved, so it is guarded again. */
export function resumeUnsavedWork() {
  document.removeEventListener("input", onTyping, true);
  if (!released.size) return;
  released.clear();
  changed();
}

/** Registers one editor; `holds` is asked again at the moment of leaving. Returns the way out. */
export function registerUnsavedWork(scope: UnsavedScope | null, holds: () => boolean = () => true) {
  const editor: Editor = { scope, holds };
  editors.add(editor); changed();
  return () => { released.delete(editor); if (editors.delete(editor)) changed(); };
}

/** Call in every editor: `dirty` is true while it holds input that leaving the page would lose. */
export function useUnsavedWork(dirty: boolean) {
  const scope = useContext(UnsavedScopeContext);
  useEffect(() => dirty ? registerUnsavedWork(scope) : undefined, [dirty, scope]);
}

/** For a form that keeps a "was touched" flag: a value put back to what was loaded is no unsaved work. */
export function useUnsavedDraft(touched: boolean, value: unknown) {
  const now = JSON.stringify(value);
  const [loaded, setLoaded] = useState(now);
  useEffect(() => { if (!touched) setLoaded(now); }, [touched, now]);
  useUnsavedWork(touched && now !== loaded);
}

/** For a form that is filled from its first values and may stay open after a save. The function it returns says "this was sent": give
 *  it to `mutate(..., { onSuccess })`, which keeps the values of the moment of sending, so text typed while saving is still
 *  unsaved. (`useMutation`'s own `onSuccess` is replaced on every render and would count that text as sent.) */
export function useUnsavedForm(value: unknown) {
  const now = JSON.stringify(value);
  const [saved, setSaved] = useState(now);
  useUnsavedWork(now !== saved);
  return () => setSaved(now);
}

/** Does a set of answers hold anything the person filled in? An untouched question is absent, empty or unticked. */
const isFilled = (value: unknown) => Array.isArray(value) ? value.length > 0 : value !== undefined && value !== null && value !== "" && value !== false;
export const anyFilled = (answers: Record<string, unknown>) =>
  Object.values(answers).some(isFilled);
/** The answers that hold something: a question that was emptied again is the same as one never answered. */
export const filledOnly = (answers: Record<string, unknown>) => Object.fromEntries(Object.entries(answers).filter(([, value]) => isFilled(value)));

/** For a small part of a screen, or below an early return, where a hook cannot go. */
export function UnsavedWork({ dirty }: { dirty: boolean }) {
  useUnsavedWork(dirty);
  return null;
}

// Long enough for `history.back()`, which moves a moment later; too short for the person to start another move.
const AGREED_MS = 500;
let agreedUntil = 0;
export const leaveAgreed = () => Date.now() < agreedUntil;
/** Call right before a move that needs no question: the person just answered this screen's own one, or the work was saved. */
export function agreeToLeave() { agreedUntil = Date.now() + AGREED_MS; }

type Question = { go: () => void; stay?: () => void; message?: string };
let ask: ((question: Question) => void) | null = null;
/** `LeaveGuard` answers `leaveThen` while it is mounted. */
export function answerLeaveThen(next: (question: Question) => void) {
  ask = next;
  return () => { if (ask === next) ask = null; };
}
/**
 * For a change that is not a move of the router but takes editors off the screen: another space, another tab, another
 * language. Runs `go` at once when nothing is unsaved, else only after "Leave page". Change state inside `go`, never
 * before it: once the form is gone there is nothing left to ask about. `stay` runs after "Keep editing".
 */
export function leaveThen(go: () => void, { scope, message, stay }: { scope?: UnsavedScope; message?: string; stay?: () => void } = {}) {
  if (ask && hasUnsavedWork(scope) && !leaveAgreed()) ask({ go, message, stay });
  else go();
}

/** A download by address keeps the page, so the browser's "leave site?" box must not ask. */
export function startDownload(url: string) {
  agreeToLeave();
  window.location.assign(url);
}

// A query change on the same page is a question only when the person made the move (Back, Forward, a link, the settings
// menu). A page that rewrites its own address, for example a drawer that closes after its own question, never asks.
let personMoving = false;
export const isPersonMoving = () => personMoving;
/** Call right before a navigation the person asked for, in the same tick. */
export function markPersonMove() {
  personMoving = true;
  setTimeout(() => { personMoving = false; }, 0);
}

/** Query keys that filter, sort or page a list. Changing them keeps the editor on screen; any other key may swap it. */
const LIST_KEY = /(^|[._-])(q|search|page|ordering|sort|status|state|columns|density|lang)$|[a-z](Q|Page)$/;
type Place = { pathname: string; search: string };

/** Would this move take the editor off the screen? A change of only the hash never does. */
export function leavesEditor(from: Place, to: Place, byPerson: boolean): boolean {
  if (from.pathname !== to.pathname) return true;
  if (!byPerson || from.search === to.search) return false;
  const before = new URLSearchParams(from.search), after = new URLSearchParams(to.search);
  return [...new Set([...before.keys(), ...after.keys()])]
    .some(key => !LIST_KEY.test(key) && before.getAll(key).join("\0") !== after.getAll(key).join("\0"));
}
