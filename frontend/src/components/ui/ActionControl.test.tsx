import { render, screen, fireEvent } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ActionControl } from "./ActionControl";
import { expectNoA11yViolations } from "../../test/axe";

it("ActionControl renders its contract and remains accessible", async () => {
  
  const click = vi.fn();
  const { container, rerender } = render(<ActionControl action={{label:"Save",disabled:true,disabledReason:"Choose an item",onClick:click}} />);
  // A disabled action with a reason stays focusable so its visible reason can be reached (P5-F2).
  const button = screen.getByRole("button", {name:"Save"});
  expect(button).toHaveAttribute("aria-disabled", "true");
  expect(button).toHaveAccessibleDescription("Choose an item");
  expect(screen.getByText("Choose an item")).toBeVisible();
  expect(screen.getByText("Choose an item")).not.toHaveClass("sr-only");
  button.focus();
  expect(button).toHaveFocus();
  fireEvent.click(button);
  expect(click).not.toHaveBeenCalled();
  await expectNoA11yViolations(container);
  rerender(<ActionControl action={{label:"Save",disabled:true,onClick:click}} />);
  expect(screen.getByRole("button", {name:"Save"})).toBeDisabled();
  rerender(<ActionControl action={{label:"Save",pending:true,pendingLabel:"Saving…",disabledReason:"Choose an item",onClick:click}} />);
  expect(screen.getByRole("button", {name:"Saving…"})).toBeDisabled();
  expect(screen.queryByText("Choose an item")).not.toBeInTheDocument();
});

it("blocks pending links, preserves external-link safety and adds the confirmation ellipsis once", async () => {
  const click = vi.fn();
  const { container, rerender } = render(<ActionControl action={{label:"Delete",confirms:true,onClick:click}} />);
  expect(screen.getByRole("button", {name:"Delete…"})).toBeVisible();
  rerender(<ActionControl action={{label:"Delete…",confirms:true,onClick:click}} />);
  expect(screen.getByRole("button", {name:"Delete…"})).toBeVisible();
  rerender(<ActionControl action={{label:"View",href:"/view",onClick:click,pending:true,pendingLabel:"Opening…"}} />);
  const link = screen.getByRole("link", {name:"Opening…"});
  expect(link).toHaveAttribute("aria-disabled", "true");
  expect(link).not.toHaveAttribute("href");
  fireEvent.click(link);
  expect(click).not.toHaveBeenCalled();
  rerender(<ActionControl action={{label:"View",href:"/view",external:true}} />);
  expect(screen.getByRole("link")).toHaveAttribute("rel", "noopener noreferrer");
  await expectNoA11yViolations(container);
});
