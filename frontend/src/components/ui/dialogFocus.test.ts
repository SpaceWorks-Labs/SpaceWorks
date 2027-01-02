import { afterEach, describe, expect, it, vi } from "vitest";

import {
  consumePendingRestore,
  getSnapshot,
  isTopmost,
  popDialog,
  pushDialog,
  trapDialogFocus,
} from "./dialogFocus";

const tokens: symbol[] = [];

function addLayer(zIndex = "0") {
  const layer = document.createElement("div");
  layer.style.zIndex = zIndex;
  document.body.append(layer);
  return layer;
}

function pushLayer(layer: HTMLElement, previousFocus: HTMLElement | null = null) {
  const panel = document.createElement("div");
  layer.append(panel);
  const token = pushDialog({
    previousFocus,
    getPanel: () => panel,
    getLayer: () => layer,
  });
  tokens.push(token);
  return token;
}

afterEach(() => {
  while (tokens.length) popDialog(tokens.pop()!);
  consumePendingRestore(null);
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

describe("dialog focus store", () => {
  it.each([["lower", [0, 1]], ["upper", [1, 0]]])("returns focus into the drawer when both layers left the page first, %s popped first", (_name, order) => {
    const drawer = document.createElement("div");
    const opener = document.createElement("button");
    drawer.append(document.createElement("button"), opener);
    const drawerLayer = addLayer("1");
    drawerLayer.append(drawer);
    tokens.push(pushDialog({ previousFocus: null, getPanel: () => drawer, getLayer: () => drawerLayer }));
    const layers = [addLayer("2"), addLayer("3")];
    const inside = document.createElement("button");
    layers[0].append(inside);
    const pair = [pushLayer(layers[0], opener), pushLayer(layers[1], inside)];
    layers.forEach(layer => layer.remove());
    order.forEach(index => popDialog(pair[index]));
    consumePendingRestore(drawer);
    expect(document.activeElement).toBe(opener);
  });

  it("returns focus to the opener when a dialog and the question above it close together (screens-02a F9)", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    const flow = pushLayer(addLayer("1"), opener);
    const inside = document.createElement("button");
    document.body.append(inside);
    const question = pushLayer(addLayer("2"), inside);
    inside.remove();
    popDialog(flow);
    popDialog(question);
    expect(document.activeElement).toBe(opener);
  });

  it("tracks the top through push and order-independent, idempotent pops", () => {
    const first = pushLayer(addLayer("10"));
    const second = pushLayer(addLayer("20"));

    expect(getSnapshot()).toBe(second);
    expect(isTopmost(second)).toBe(true);

    popDialog(first);
    popDialog(first);
    popDialog(Symbol("unknown"));
    expect(getSnapshot()).toBe(second);

    popDialog(second);
    expect(getSnapshot()).toBeNull();
  });

  it("uses document order to break equal-z ties", () => {
    const earlierLayer = addLayer("100");
    const laterLayer = addLayer("100");

    const later = pushLayer(laterLayer);
    pushLayer(earlierLayer);

    expect(getSnapshot()).toBe(later);
  });

  it("lets a higher z-index win regardless of push order", () => {
    const highLayer = addLayer("200");
    const lowLayer = addLayer("50");

    const high = pushLayer(highLayer);
    pushLayer(lowLayer);

    expect(getSnapshot()).toBe(high);
  });

  it("does not queue focus restoration when a non-top entry is popped", () => {
    const lowerOpener = document.createElement("button");
    const currentFocus = document.createElement("button");
    const topPanel = document.createElement("div");
    const topFirst = document.createElement("button");
    document.body.append(lowerOpener, currentFocus);

    const lower = pushLayer(addLayer("10"), lowerOpener);
    const topLayer = addLayer("20");
    topPanel.append(topFirst);
    topLayer.append(topPanel);
    const top = pushDialog({
      previousFocus: null,
      getPanel: () => topPanel,
      getLayer: () => topLayer,
    });
    tokens.push(top);

    currentFocus.focus();
    popDialog(lower);
    consumePendingRestore(topPanel);

    expect(document.activeElement).toBe(currentFocus);
  });

  it("restores a connected opener immediately when the last dialog pops", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    const token = pushLayer(addLayer("10"), opener);

    popDialog(token);

    expect(document.activeElement).toBe(opener);
  });

  it("falls back to document.body when the last dialog's opener is detached", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    const token = pushLayer(addLayer("10"), opener);
    opener.remove();
    const bodyFocus = vi.spyOn(document.body, "focus");

    popDialog(token);

    expect(bodyFocus).toHaveBeenCalledOnce();
  });
});

// screens-06-r3 F4: the focus never falls out of a dialog.
describe("focus that would be lost", () => {
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  function openDialog(opener: HTMLElement | null = null) {
    const layer = addLayer("10");
    const panel = document.createElement("div");
    panel.setAttribute("role", "dialog");
    panel.tabIndex = -1;
    panel.innerHTML = "<button>First</button><p>Plain text</p><button>Last</button>";
    layer.append(panel);
    const token = pushDialog({ previousFocus: opener, getPanel: () => panel, getLayer: () => layer });
    tokens.push(token);
    const [first, last] = panel.querySelectorAll("button");
    return { layer, panel, token, first, last };
  }
  function mainAndOpener() {
    document.body.innerHTML = '<main id="main-content" tabindex="-1"><button>Archive</button></main>';
    return { main: document.querySelector("main")!, opener: document.querySelector("button")! };
  }
  const tab = (panel: HTMLElement, shiftKey: boolean) => {
    const event = new KeyboardEvent("keydown", { key: "Tab", shiftKey, cancelable: true });
    trapDialogFocus(event, panel);
    return event.defaultPrevented;
  };

  it.each([[true, "Last"], [false, "First"]])("Tab from the dialog itself stays inside (Shift %s)", (shift, name) => {
    getSelection()?.removeAllRanges();
    const { panel } = openDialog();
    panel.focus();
    expect(tab(panel, shift)).toBe(true);
    expect(document.activeElement?.textContent).toBe(name);
  });

  it.each([[true, "First"], [false, "Last"]])("Tab after a press on plain text goes on from there (Shift %s)", (shift, name) => {
    const { panel } = openDialog();
    panel.focus(); // As in a browser: the press moves the focus first, then sets the caret.
    getSelection()?.collapse(panel.querySelector("p")!.firstChild, 2);
    tab(panel, shift);
    expect(document.activeElement?.textContent).toBe(name);
  });

  it("takes the focus of a button that is switched off, and gives it back", async () => {
    const { panel, last } = openDialog();
    last.focus();
    last.disabled = true;
    await settle();
    expect(document.activeElement).toBe(panel);
    last.disabled = false;
    await settle();
    expect(document.activeElement).toBe(last);
  });

  it("takes the focus of a button that is gone", async () => {
    const { panel, last } = openDialog();
    last.focus();
    last.remove();
    await settle();
    expect(document.activeElement).toBe(panel);
  });

  it.each(["gone", "switched off"])("goes to the page's main part when the opener is %s", state => {
    const { main, opener } = mainAndOpener();
    const { token, layer } = openDialog(opener);
    if (state === "gone") opener.remove(); else opener.disabled = true;
    layer.remove();
    popDialog(token);
    expect(document.activeElement).toBe(main);
  });

  it("also when the opener goes a moment later, but never from where the person went on", async () => {
    const { main, opener } = mainAndOpener();
    const first = openDialog(opener);
    first.layer.remove();
    popDialog(first.token);
    expect(document.activeElement).toBe(opener);
    opener.remove();
    await settle();
    expect(document.activeElement).toBe(main);

    const other = document.createElement("input");
    main.append(opener, other);
    const second = openDialog(opener);
    second.layer.remove();
    popDialog(second.token);
    other.focus();
    opener.remove();
    await settle();
    expect(document.activeElement).toBe(other);
  });
});

it.each([[2000, true], [600, false]])("keeps room for the scroll bar only on a page that scrolls: %i px (screens-06-r3 F6)", (height, scrolls) => {
  vi.spyOn(document.documentElement, "clientHeight", "get").mockReturnValue(700);
  vi.spyOn(document.documentElement, "scrollHeight", "get").mockReturnValue(Math.max(700, height));
  pushLayer(addLayer("10"));
  expect(document.documentElement.classList.contains("sw-page-scrolls")).toBe(scrolls);
});
