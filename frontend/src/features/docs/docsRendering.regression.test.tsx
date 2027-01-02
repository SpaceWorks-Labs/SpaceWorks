import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { buildCurl } from "./apiReference/apiCurl";
import { CopyButton } from "./DocsCode";
import { DocsMarkdown } from "./DocsMarkdown";
import type { DocEntry } from "./docsTypes";

const clipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");
afterEach(() => {
  if (clipboard) Object.defineProperty(navigator, "clipboard", clipboard);
  else Reflect.deleteProperty(navigator, "clipboard");
});

it("keeps a selected code tab across a parent rerender", () => {
  const body = ["```bash", "./install.sh", "```", "", "```powershell", "install.ps1", "```"].join("\n");
  const index: DocEntry[] = [];
  const view = () => <MemoryRouter><DocsMarkdown body={body} source="install.md" index={index} onRendered={() => undefined} /></MemoryRouter>;
  const { rerender } = render(view());
  fireEvent.click(screen.getByRole("tab", { name: "PowerShell" }));
  rerender(view());
  expect(screen.getByRole("tab", { name: "PowerShell" })).toHaveAttribute("aria-selected", "true");
});

it("explains a clipboard failure", async () => {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
  render(<CopyButton text="curl" />);
  fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
  expect(await screen.findByText("Couldn't copy. Select the text to copy it.")).toBeVisible();
});

it("lets the shell expand authentication variables in generated commands", () => {
  const op = { operationId: "list", method: "GET", path: "/api/v1/tools", summary: "List tools", anonymous: false,
    parameters: [], responses: [], notes: {} };
  expect(buildCurl({ ...op, security: ["jwtAuth"] }, {}, "https://space.test")).toContain('-H "Authorization: Bearer $SPACEWORKS_TOKEN"');
  expect(buildCurl({ ...op, security: ["PublishableKey"] }, {}, "https://space.test")).toContain('-H "X-Publishable-Key: $SPACEWORKS_PUBLISHABLE_KEY"');
});
