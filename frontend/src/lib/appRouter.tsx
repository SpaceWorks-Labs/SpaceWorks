import type { ReactNode } from "react";
import { createBrowserRouter, useRouteError } from "react-router-dom";

import { LeaveGuard } from "./LeaveGuard";

/** The router would replace a crashed app with its own English error page. Pass the error on, as without it: the app's
 *  own boundaries come first, and what they do not catch still reaches the browser's error reporting. */
function PassRouteError(): never { throw useRouteError(); }

const historyIndex = () => (window.history.state as { idx?: number } | null)?.idx;

/**
 * The app's router. `App` keeps its own `<Routes>`; the single catch-all route exists because only a data router can
 * hold a Back press while `LeaveGuard` asks.
 *
 * To undo a Back press the router compares positions it keeps in `history.state`. An in-page link such as "Skip to
 * content" makes an entry without one, and the next Back would then leave unasked, so such an entry gets its number here,
 * before the router looks at it.
 */
export function createAppRouter(tree: ReactNode) {
  let last = 0;
  const onPop = () => {
    const index = historyIndex();
    if (index == null) window.history.replaceState({ ...window.history.state, idx: last + 1 }, "", window.location.href);
    last = index ?? last + 1;
  };
  window.addEventListener("popstate", onPop, true);
  const router = createBrowserRouter([{ path: "*", element: <><LeaveGuard />{tree}</>, errorElement: <PassRouteError /> }]);
  const note = () => { last = historyIndex() ?? last; };
  note();
  router.subscribe(note);
  return router;
}
