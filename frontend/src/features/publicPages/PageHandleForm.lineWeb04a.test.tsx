/** line-web-04a P2-F6: the handle input's `pattern` compiles under the `v` flag browsers use. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { HANDLE_PATTERN } from "../profile/publicProfileApi";
import { PageHandleForm } from "./PageHandleForm";
import type { EditorState } from "./pageTypes";

it("gives the browser a pattern it can compile, matching the same handles", () => {
  render(<QueryClientProvider client={new QueryClient()}>
    <PageHandleForm state={{ handle: "lab", version: 1 } as unknown as EditorState} owner={{ kind: "makerspace", id: 1 }} disabled={false} run={() => undefined} />
  </QueryClientProvider>);
  const pattern = screen.getByLabelText("Handle").getAttribute("pattern")!;
  const browser = new RegExp(`^(?:${pattern})$`, "v");
  for (const sample of ["my-lab.x", "a_b", "lab", "-bad", "ab", "Bad", "bad-"]) expect(browser.test(sample)).toBe(HANDLE_PATTERN.test(sample));
});
