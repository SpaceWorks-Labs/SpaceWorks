import { useLayoutEffect, useState } from "react";

/** How many list rows a panel may show. Nobody can scroll a wall screen, so when the page is taller than the glass
 *  this drops one row at a time, before the browser paints, down to one (screens-09 F5). `resetKey` changes with the
 *  data, so a shorter list grows back. `slack` covers the few pixels of burn-in drift. */
export function useFittedRows(start: number, resetKey: string, fit: boolean, slack = 12) {
  const [fitted, setFitted] = useState({ key: "", rows: start });
  const [height, setHeight] = useState(() => window.innerHeight);
  const key = `${resetKey}/${start}/${height}`;
  const rows = fitted.key === key ? fitted.rows : start;
  useLayoutEffect(() => {
    if (!fit) return undefined;
    const resized = () => setHeight(window.innerHeight);
    window.addEventListener("resize", resized);
    return () => window.removeEventListener("resize", resized);
  }, [fit]);
  useLayoutEffect(() => {
    if (fit && rows > 1 && document.documentElement.scrollHeight > window.innerHeight + slack) setFitted({ key, rows: rows - 1 });
  }, [fit, key, rows, slack]);
  return rows;
}
