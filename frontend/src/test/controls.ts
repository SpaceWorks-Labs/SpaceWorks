/** True only when a control can be used: neither natively disabled nor blocked with `aria-disabled`
 *  (a blocked action stays focusable so its reason can be read). */
export const isUsable = (control: Element) =>
  !control.matches(":disabled") && control.getAttribute("aria-disabled") !== "true";
