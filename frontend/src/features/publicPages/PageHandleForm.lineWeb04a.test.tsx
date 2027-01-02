/** line-web-04a P2-F6: the handle input's `pattern` compiles under the `v` flag browsers use; r2 F8: the rule is written and Claim says why. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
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

it("writes the handle rule under the field and says why Claim is blocked (line-web-04a-r2 F8)", () => {
  const run = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <PageHandleForm state={{ handle: null, version: 1 } as unknown as EditorState} owner={{ kind: "makerspace", id: 1 }} disabled={false} run={run} />
  </QueryClientProvider>);
  const field = screen.getByLabelText("Handle");
  fireEvent.change(field, { target: { value: "-bad" } });
  expect(field).toHaveAccessibleDescription(/3 to 30 characters.*Start and end with a letter or number\./);
  const claim = screen.getByRole("button", { name: "Claim handle" });
  expect(claim).toHaveAttribute("aria-disabled", "true");
  claim.focus();
  expect(claim).toHaveFocus();
  expect(claim).toHaveAccessibleDescription("Use a handle that follows the rule above.");
  fireEvent.click(claim);
  expect(run).not.toHaveBeenCalled();
  fireEvent.change(field, { target: { value: "good-lab" } });
  fireEvent.click(claim);
  expect(run).toHaveBeenCalledWith({ action: "handle", version: 1, handle: "good-lab" });
});
