import { render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useBarRoom } from "./useBarRoom";

function Bar({ shown = true, position }: { shown?: boolean; position: "sticky" | "fixed" | "static" }) {
  const ref = useBarRoom(shown);
  return <div ref={ref} style={{ position, top: position === "sticky" ? "64px" : undefined }}>Bar</div>;
}
const room = (side: string) => document.documentElement.style.getPropertyValue(`--sw-bar-${side}`);
afterEach(() => vi.restoreAllMocks());

// screens-06-r3 F3: the page learns how much the bar covers, whichever end it stands at.
it.each([["sticky", "266px", "0px"], ["fixed", "0px", "276px"], ["static", "0px", "0px"]] as const)("a %s bar", (position, top, bottom) => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: window.innerHeight - 268, height: 194 } as DOMRect);
  const view = render(<Bar position={position} />);
  expect([room("top"), room("bottom")]).toEqual([top, bottom]);
  view.rerender(<Bar position={position} shown={false} />);
  expect([room("top"), room("bottom")]).toEqual(["", ""]);
});
