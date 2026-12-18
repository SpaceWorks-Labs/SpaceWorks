import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useDeskPrintQueue, type QueuedPrint } from "./useDeskPrintQueue";

afterEach(() => vi.unstubAllGlobals());

it("releases replaced faces and all remaining faces on unmount", () => {
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", Object.assign(class extends URL {}, { revokeObjectURL }));
  const item = (url: string): QueuedPrint => ({
    id: "card1", label: "Card 1", stockKey: "cr80", widthMm: 54, heightMm: 86, faces: [url],
  });
  const { result, unmount } = renderHook(useDeskPrintQueue);
  act(() => { result.current.remember(item("blob:first")); result.current.remember(item("blob:second")); });
  expect(revokeObjectURL.mock.calls).toEqual([["blob:first"]]);
  expect(result.current.queue[0].faces).toEqual(["blob:second"]);
  unmount();
  expect(revokeObjectURL.mock.calls).toEqual([["blob:first"], ["blob:second"]]);
});
