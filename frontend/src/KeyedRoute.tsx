import { Fragment, type ReactNode } from "react";
import { useParams } from "react-router-dom";

/** A route can reuse its element while its record or space changes. Key its subtree by the named params. */
export function KeyedRoute({ children }: { children: ReactNode }) {
  const params = useParams();
  const identity = Object.entries(params).filter(([name]) => name !== "*").sort(([left], [right]) => left.localeCompare(right));
  return <Fragment key={JSON.stringify(identity)}>{children}</Fragment>;
}
