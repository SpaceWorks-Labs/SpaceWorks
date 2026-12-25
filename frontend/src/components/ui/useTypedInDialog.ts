import { useContext, useEffect, useRef, type RefObject } from "react";
import { registerUnsavedWork, UnsavedScopeContext } from "../../lib/unsavedWork";

type Field = HTMLInputElement | HTMLTextAreaElement;
/** Fields a person writes or dates in. Choices (lists, checkboxes, sliders) are redone with one tap, a search is not
 *  work, and a password or one-time code must be typed again anyway. */
const TYPES = new Set(["text", "email", "url", "tel", "number", "date", "datetime-local", "month", "week", "time"]);
const isEditable = (node: unknown): node is HTMLElement => node instanceof HTMLElement && node.getAttribute("contenteditable") !== null
  && node.getAttribute("contenteditable") !== "false";
function isField(node: unknown): node is Field | HTMLElement {
  if (node instanceof HTMLTextAreaElement) return !node.readOnly;
  if (!(node instanceof HTMLInputElement)) return isEditable(node);
  return TYPES.has(node.type) && !node.readOnly && !/combobox|searchbox/.test(node.getAttribute("role") ?? "")
    && node.autocomplete !== "one-time-code";
}
const read = (node: Field | HTMLElement) => "value" in node ? (node as Field).value : node.textContent ?? "";

/**
 * Notices text typed in a dialog's own fields and registers the dialog with the leave guard (decision 2317), so no form
 * in a dialog has to do it. A field counts while it is on screen and differs from what it held before the typing: text
 * put back, a form cleared after a save, or a dialog that now shows its result asks nothing. A dialog opened from this
 * one lives elsewhere in the page and looks after itself. Returns the question "is something typed now?".
 */
export function useTypedInDialog(panel: RefObject<HTMLElement | null>, active: boolean): () => boolean {
  const scope = useContext(UnsavedScopeContext);
  const before = useRef(new Map<Field | HTMLElement, string>());
  const typed = useRef(() => [...before.current].some(([node, value]) => node.isConnected && read(node) !== value));

  useEffect(() => {
    const element = panel.current;
    if (!active || !element) return;
    const values = before.current;
    let leave: (() => void) | null = null;
    const changedByPerson = new WeakSet<object>();
    element.querySelectorAll("input, textarea, [contenteditable]").forEach(node => { if (isField(node)) values.set(node, read(node)); });
    // A field that appeared later, or was filled by the app since: what it holds when the person enters it is the start.
    const onFocus = (event: FocusEvent) => { if (isField(event.target) && !(changedByPerson.has(event.target) && values.get(event.target) !== read(event.target))) values.set(event.target, read(event.target)); };
    const onInput = (event: Event) => {
      const node = event.target;
      if (!isField(node)) return;
      if (!values.has(node)) values.set(node, "");
      changedByPerson.add(node);
      if (typed.current()) leave ??= registerUnsavedWork(scope, typed.current);
      else { leave?.(); leave = null; }
    };
    element.addEventListener("focusin", onFocus);
    element.addEventListener("input", onInput);
    return () => {
      element.removeEventListener("focusin", onFocus);
      element.removeEventListener("input", onInput);
      leave?.(); values.clear();
    };
  }, [active, panel, scope]);
  return typed.current;
}
