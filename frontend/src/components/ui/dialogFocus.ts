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
  const edges = event.shiftKey ? [own[0], toasts[0]] : [own[own.length - 1], toasts[toasts.length - 1]];
  const current = document.activeElement as HTMLElement;
  if (!edges.includes(current)) return;
  event.preventDefault();
  items[(items.indexOf(current) + (event.shiftKey ? -1 : 1) + items.length) % items.length].focus();
}

export type DialogEntry = {
  token: symbol;
  previousFocus: HTMLElement | null;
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

function restoreFocus(previousFocus: HTMLElement | null) {
  if (previousFocus?.isConnected) {
    previousFocus.focus();
  } else {
    document.body.focus();
  }
}

export function subscribe(callback: () => void) {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

export function getSnapshot() {
  return topToken;
}

export function pushDialog(entry: Omit<DialogEntry, "token">) {
  const token = Symbol("dialog");
  stack.push({ ...entry, token });
  recomputeTop();
  notifyListeners();
  return token;
}

export function popDialog(token: symbol) {
  const index = stack.findIndex((entry) => entry.token === token);
  if (index === -1) return;

  const before = topToken;
  const [entry] = stack.splice(index, 1);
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
