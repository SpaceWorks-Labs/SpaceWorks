export const focusableSelector = [
  "a[href]",
  "button:not([disabled])",
  "textarea:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "[tabindex]:not([tabindex='-1'])",
  "[contenteditable]:not([contenteditable='false'])",
  "summary",
].join(",");

// Style-based rather than layout-based: unlike offsetParent it keeps fixed-position descendants, and unlike
// getClientRects() it still works where nothing is laid out (jsdom).
function isRendered(item: HTMLElement) {
  if (getComputedStyle(item).visibility === "hidden") return false;
  for (let node: HTMLElement | null = item; node; node = node.parentElement) {
    if (node.hidden || getComputedStyle(node).display === "none") return false;
  }
  return true;
}

export function focusFirstDialogElement(panel: HTMLElement) {
  const target = Array.from(panel.querySelectorAll<HTMLElement>(focusableSelector)).find(isRendered) ?? panel;
  target.focus();
}

const tabStops = (root: HTMLElement) => Array.from(root.querySelectorAll<HTMLElement>(focusableSelector))
  .filter((item) => !item.hasAttribute("disabled") && !item.closest("[inert]") && isRendered(item));

/** Keeps Tab inside the dialog, plus the toasts shown above it: an Undo has a time limit, so it stays reachable. */
export function trapDialogFocus(event: KeyboardEvent, panel: HTMLElement) {
  if (event.key !== "Tab") return;
  const own = tabStops(panel);
  const host = document.querySelector<HTMLElement>("[data-toast-host]");
  const toasts = host ? tabStops(host) : [];
  const items = [...own, ...toasts];
  if (!items.length) {
    event.preventDefault();
    panel.focus();
    return;
  }
  // The two groups are apart in the document, so moving between them (and around the end) is done here.
  if (!panel.contains(document.activeElement) && !host?.contains(document.activeElement) || document.activeElement === panel) {
    // The dialog itself or nothing has the focus, after a press on plain text or when the used button went away: the
    // browser would go on from there and could leave the dialog. Go on from the pressed text instead (screens-06-r3 F4).
    event.preventDefault();
    const from = getSelection()?.anchorNode;
    const at = from && from !== panel && panel.contains(from) ? from : null;
    const side = event.shiftKey ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING;
    const beside = at ? own.filter((item) => at.compareDocumentPosition(item) & side) : [];
    (event.shiftKey ? beside[beside.length - 1] ?? items[items.length - 1] : beside[0] ?? items[0]).focus();
    return;
  }
  const edges = event.shiftKey ? [own[0], toasts[0]] : [own[own.length - 1], toasts[toasts.length - 1]];
  const current = document.activeElement as HTMLElement;
  if (!edges.includes(current)) return;
  event.preventDefault();
  items[(items.indexOf(current) + (event.shiftKey ? -1 : 1) + items.length) % items.length].focus();
}

export type DialogEntry = {
  token: symbol;
  previousFocus: HTMLElement | null;
  release?: () => void;
  getPanel: () => HTMLElement | null;
  getLayer: () => HTMLElement | null;
};

const stack: DialogEntry[] = [];
const listeners = new Set<() => void>();
let topToken: symbol | null = null;
let pendingRestore: { previousFocus: HTMLElement | null } | null = null;

function recomputeTop() {
  let topEntry: DialogEntry | null = null;
  let topLayer: HTMLElement | null = null;
  let topZIndex = Number.NEGATIVE_INFINITY;

  for (const entry of stack) {
    const layer = entry.getLayer();
    if (!layer?.isConnected) continue;

    const parsedZIndex = Number.parseFloat(getComputedStyle(layer).zIndex);
    const zIndex = Number.isNaN(parsedZIndex) ? 0 : parsedZIndex;
    const followsCurrent =
      topLayer !== null &&
      Boolean(topLayer.compareDocumentPosition(layer) & Node.DOCUMENT_POSITION_FOLLOWING);

    if (topEntry === null || zIndex > topZIndex || (zIndex === topZIndex && followsCurrent)) {
      topEntry = entry;
      topLayer = layer;
      topZIndex = zIndex;
    }
  }

  topToken = topEntry?.token ?? null;
}

function notifyListeners() {
  listeners.forEach((listener) => listener());
}

/** Nothing on the page has the focus: it is on the body, on a control that was just switched off, or on a dialog as a whole. */
export function focusIsLost() {
  const active = document.activeElement;
  return !active || active === document.body || active.matches(":disabled, [role='dialog'], [role='alertdialog']");
}

const LATER_MS = 5000;
let stopWatching: (() => void) | undefined;

/**
 * Back to the control that opened the dialog. A saved change often removes or switches off that control, at once or when
 * the list loads again a moment later; the page's main part then takes the focus, because the body cannot (screens-06-r3 F4).
 */
function restoreFocus(previousFocus: HTMLElement | null) {
  stopWatching?.();
  previousFocus?.focus();
  const check = () => {
    if (document.activeElement === previousFocus && !previousFocus?.matches(":disabled")) return;
    stopWatching?.();
    if (focusIsLost()) (document.getElementById("main-content") ?? document.body).focus({ preventScroll: true });
  };
  const observer = new MutationObserver(check);
  const timer = setTimeout(() => stopWatching?.(), LATER_MS);
  stopWatching = () => { observer.disconnect(); clearTimeout(timer); stopWatching = undefined; };
  observer.observe(document.body, { subtree: true, childList: true, attributeFilter: ["disabled"] });
  check();
}

/** While the dialog is on top the focus never stays on nothing: a pressed button that is switched off or removed hands it
 *  to the dialog, and gets it back when it is switched on again, for example after a refused save. */
function keepFocusInside(token: symbol, panel: HTMLElement) {
  let lost: HTMLElement | null = null;
  let last: Element | null = null;
  const observer = new MutationObserver(() => {
    if (topToken !== token || !panel.isConnected) return;
    const active = document.activeElement;
    if (active === panel && lost?.isConnected && !lost.matches(":disabled")) lost.focus({ preventScroll: true });
    else if (active !== panel && focusIsLost()) {
      const used = active?.matches(":disabled") ? active : last;
      lost = used instanceof HTMLElement ? used : null;
      panel.focus({ preventScroll: true });
    }
  });
  const onFocus = (event: FocusEvent) => { if (event.target !== panel) { last = event.target as Element; lost = null; } };
  panel.addEventListener("focusin", onFocus);
  observer.observe(panel, { subtree: true, childList: true, attributeFilter: ["disabled"] });
  return () => { observer.disconnect(); panel.removeEventListener("focusin", onFocus); };
}

export function subscribe(callback: () => void) {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

export function getSnapshot() {
  return topToken;
}

export function pushDialog(entry: Omit<DialogEntry, "token" | "release">) {
  const token = Symbol("dialog");
  const panel = entry.getPanel();
  const page = document.documentElement;
  stopWatching?.();
  if (!stack.length) page.classList.toggle("sw-page-scrolls", page.scrollHeight > page.clientHeight);
  stack.push({ ...entry, token, release: panel ? keepFocusInside(token, panel) : undefined });
  recomputeTop();
  notifyListeners();
  return token;
}

export function popDialog(token: symbol) {
  const index = stack.findIndex((entry) => entry.token === token);
  if (index === -1) return;

  const before = topToken;
  const [entry] = stack.splice(index, 1);
  entry.release?.();
  // A dialog closed under another one (a "Leave this task?" question): the upper one was opened from inside it,
  // so it takes over where focus goes back to. Otherwise that place is lost (screens-02a F9).
  if (before !== token && stack[index]) stack[index].previousFocus = entry.previousFocus;
  recomputeTop();

  // Two dialogs unmounted together leave the page before either is popped, so the top can change on the lower one's turn.
  if (topToken !== before) {
    if (topToken === null) {
      pendingRestore = null;
      restoreFocus(entry.previousFocus);
    } else {
      pendingRestore = { previousFocus: entry.previousFocus };
    }
  } else if (pendingRestore && !pendingRestore.previousFocus?.isConnected) {
    pendingRestore = { previousFocus: entry.previousFocus };
  }

  notifyListeners();
}

export function isTopmost(token: symbol) {
  return topToken === token;
}

export function consumePendingRestore(panel: HTMLElement | null) {
  const pending = pendingRestore;
  if (!pending) return;
  pendingRestore = null;

  const previousFocus = pending.previousFocus;
  if (panel && previousFocus?.isConnected && panel.contains(previousFocus)) {
    previousFocus.focus();
    return;
  }
  if (panel) focusFirstDialogElement(panel);
}
