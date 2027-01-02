import { useLayoutEffect, useRef } from "react";

const GAP = 8;

/**
 * Tells the page how much of it a selection bar covers, so a control that gets the focus is scrolled clear of the bar
 * (WCAG 2.4.11, screens-06-r3 F3). The bar grows with its actions and its wrapped rows, so it is measured, never guessed.
 * responsive.css uses `--sw-bar-top` and `--sw-bar-bottom` for the scroll padding and for the room below the list.
 * Put the ref on the element that sticks and give it the class `sw-selection-bar`: in a low window it then stands in the page.
 */
export function useBarRoom(shown: boolean) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const bar = ref.current;
    if (!shown || !bar) return;
    const page = document.documentElement.style;
    const measure = () => {
      const { position, top } = getComputedStyle(bar);
      const box = bar.getBoundingClientRect();
      page.setProperty("--sw-bar-top", position === "sticky" ? `${(Number.parseFloat(top) || 0) + box.height + GAP}px` : "0px");
      page.setProperty("--sw-bar-bottom", position === "fixed" ? `${window.innerHeight - box.top + GAP}px` : "0px");
    };
    measure();
    const observer = typeof ResizeObserver === "undefined" ? undefined : new ResizeObserver(measure);
    observer?.observe(bar, { box: "border-box" });
    window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      page.removeProperty("--sw-bar-top");
      page.removeProperty("--sw-bar-bottom");
    };
  }, [shown]);
  return ref;
}
