import { render, screen, fireEvent } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ListRow } from "./ListRow";
import { OverflowMenu } from "./OverflowMenu";
import { expectNoA11yViolations } from "../../test/axe";

it("ListRow renders its contract and remains accessible", async () => {
  const click=vi.fn();
  const { container } = render(<ListRow title="Demo Summit" meta="Tomorrow · Public" draft href="/events/1" identity={{kind:"date",date:"2026-10-14"}} right={<button onClick={click}>Publish</button>} />);
  expect(screen.getByRole("link")).toHaveAttribute("href","/events/1");
  expect(screen.getByRole("link").querySelector("button")).toBeNull();
  fireEvent.click(screen.getByRole("button"));
  expect(click).toHaveBeenCalledOnce();
  await expectNoA11yViolations(container);
});

it("lets an expanded action menu stack above adjacent row actions", () => {
  const cancel = vi.fn();
  render(<>
    <ListRow title="First request" onClick={vi.fn()} right={<OverflowMenu actions={[{ label: "Cancel request", onClick: cancel }]} />} />
    <ListRow title="Next request" onClick={vi.fn()} right={<button>Start handover</button>} />
  </>);
  const trigger = screen.getByRole("button", { name: "More actions" });
  const slot = trigger.closest(".z-10");
  expect(slot).toHaveClass("has-[[aria-haspopup=menu][aria-expanded=true]]:z-30");
  expect(screen.getByRole("button", { name: "Start handover" }).parentElement).toHaveClass("z-10");
  fireEvent.click(trigger);
  expect(slot?.querySelector("[aria-haspopup=menu][aria-expanded=true]")).toBe(trigger);
  fireEvent.click(screen.getByRole("menuitem", { name: "Cancel request" }));
  expect(cancel).toHaveBeenCalledOnce();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
});
