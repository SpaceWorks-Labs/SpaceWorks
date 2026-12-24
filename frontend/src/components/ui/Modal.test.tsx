import { render, screen, fireEvent } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DetailDrawer } from "./DetailDrawer";
import { Modal } from "./Modal";
import { expectNoA11yViolations } from "../../test/axe";

it("Modal renders its contract and remains accessible", async () => {
  const click=vi.fn();
  const { container } = render(<Modal open onClose={click} title="Edit name"><input aria-label="Name" /><button>Save</button></Modal>);
  expect(screen.getByRole("dialog",{name:"Edit name"})).toBeVisible();
  expect(screen.getByRole("textbox")).toHaveFocus();
  fireEvent.keyDown(document,{key:"Escape"});
  expect(click).toHaveBeenCalledOnce();
  await expectNoA11yViolations(container);
});

it.each([["dialog", Modal], ["drawer", DetailDrawer]] as const)("a %s mounted closed takes focus when it opens, keeps Tab inside and gives focus back (screens-06-r2 F1)", (_kind, Surface) => {
  const tree = (open: boolean) => <><button>Open</button><Surface open={open} title="Rename" onClose={() => undefined}><input aria-label="Name" /><button>Save</button></Surface></>;
  const { rerender } = render(tree(false));
  const opener = screen.getByRole("button", { name: "Open" });
  opener.focus();
  rerender(tree(true));
  const surface = screen.getByRole("dialog", { name: "Rename" });
  const first = document.activeElement as HTMLElement;
  expect(surface).toContainElement(first);
  fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
  expect(surface).toContainElement(document.activeElement as HTMLElement);
  expect(document.activeElement).not.toBe(first);
  fireEvent.keyDown(document.activeElement!, { key: "Tab" });
  expect(first).toHaveFocus();
  rerender(tree(false));
  expect(opener).toHaveFocus();
});
