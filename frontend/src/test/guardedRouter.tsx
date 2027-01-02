import type { ReactNode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";

import { LeaveGuard } from "../lib/LeaveGuard";

/** The app's router shape in memory: one catch-all route with the leave guard beside the tree. Create it outside `render`. */
export function guardedRouter(tree: ReactNode, initialEntries: string[] = ["/"], initialIndex?: number) {
  const router = createMemoryRouter([{ path: "*", element: <><LeaveGuard />{tree}</> }], { initialEntries, initialIndex });
  return { router, ui: <RouterProvider router={router} /> };
}
