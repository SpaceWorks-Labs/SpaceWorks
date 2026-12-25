import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";

const BLANK_BOX = "input[data-number-blank]";

/** The box's own name, without the hint or error a `Field` also puts inside its label (r4 F6). */
function boxName(box: HTMLInputElement): string {
  const byId = (box.getAttribute("aria-labelledby") ?? "").split(/\s+/).filter(Boolean)
    .map(id => box.ownerDocument.getElementById(id)?.textContent?.trim() ?? "").filter(Boolean).join(" ");
  return byId || box.getAttribute("aria-label")?.trim() || box.labels?.[0]?.textContent?.trim() || "";
}

/** The emptied number box nearest to `from`: the closest enclosing element that holds one decides. */
function nearestBlankBox(from: HTMLElement): HTMLInputElement | null {
  for (let scope = from.parentElement; scope; scope = scope.parentElement) {
    const box = scope.querySelector<HTMLInputElement>(BLANK_BOX);
    if (box) return box;
  }
  return null;
}

/**
 * A save button outside a form stays usable while a number box is empty (line-web-04b r3 F3). Pressing it calls
 * `ready(blank, event)`: with an emptied box it sends nothing, moves to the box and says which one beside the button.
 * Put `note` next to the button and `describedBy` on it.
 */
export function useBlankNumberCheck() {
  const id = useId();
  const [field, setField] = useState<string | null>(null);
  const [unreadable, setUnreadable] = useState(false);
  const ready = (blank: boolean, event: { currentTarget: HTMLElement }) => {
    if (!blank) { setField(null); return true; }
    const box = nearestBlankBox(event.currentTarget);
    box?.focus();
    setField(box ? boxName(box) : "");
    setUnreadable(box?.dataset.numberBlank === "unreadable");
    return false;
  };
  const note = field === null ? null : <p id={id} role="alert" className="text-sm text-danger">
    {field && unreadable ? t`Enter a number in "${ph({ fieldName: field })}", or empty it, before saving.`
      : field ? t`Fill in "${ph({ fieldName: field })}" before saving.` : t`Fill in every number box before saving.`}</p>;
  return { ready, note, describedBy: field === null ? undefined : id };
}
