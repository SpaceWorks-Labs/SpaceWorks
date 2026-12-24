import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { PublicPageBuilder } from "./PublicPageBuilder";
import { editorFixture } from "./pageFixtures";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
vi.mock("./PagePresentationForm", () => ({ PagePresentationForm: ({ document, onChange }: { document: object; onChange: (d: unknown) => void }) =>
  <button type="button" onClick={() => onChange({ ...document, accent_choice: "edited" })}>edit presentation</button> }));
vi.mock("./PageSectionsEditor", () => ({ PageSectionsEditor: () => null }));
vi.mock("./PageHandleForm", () => ({ PageHandleForm: () => null }));
vi.mock("./PageEditorAssets", () => ({ PageEditorAssets: () => null }));
vi.mock("./PageRevisionHistory", () => ({ PageRevisionHistory: () => null }));

const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <PublicPageBuilder owner={{ kind: "makerspace", id: 7 }} /></QueryClientProvider>);
const bar = () => screen.findByRole("group", { name: "Save and publish" });

beforeEach(() => { request.mockReset().mockImplementation(async () => editorFixture()); });
afterEach(() => { vi.unstubAllGlobals(); });

// screens-07 r2 F7: the reason and the two ways out stood at the top of a long page, far from the grey Save.
it("asks what to do about a conflict where the save buttons were", async () => {
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") throw new StructuredApiError(409, { detail: "Stale", code: "stale_version" });
    return editorFixture();
  });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "edit presentation" }));
  fireEvent.click(within(await bar()).getByRole("button", { name: "Save draft" }));
  expect(await within(await bar()).findByRole("alert")).toHaveTextContent(/The server version changed/);
  expect(within(await bar()).getByRole("button", { name: "Discard edits and reload" })).toBeVisible();
  expect(within(await bar()).getByRole("button", { name: "Reapply local edits for review" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Save draft" })).toBeNull();
  expect(screen.getAllByRole("alert")).toHaveLength(1);
});

it("keeps only the two saving buttons in the bar on a phone", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width: 639px"), addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  mount();
  expect(within(await bar()).getAllByRole("button").map(button => button.textContent)).toEqual(["Save draft", "Publish saved draft"]);
  expect(screen.getByRole("button", { name: "Validate and preview draft" })).toBeVisible();
});

// screens-07 r3 F4: the pressed button disappeared and the focus fell to the top of the page without a word.
it.each([["Reapply local edits for review", "Your edits are on the latest version. Review and save.", "Save draft"],
  ["Discard edits and reload", "The saved version is loaded.", "Public page builder"]])("moves on after %s", async (button, status, focused) => {
  let version = editorFixture().version;
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") { version += 1; throw new StructuredApiError(409, { detail: "Stale", code: "stale_version" }); }
    return { ...editorFixture(), version };
  });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "edit presentation" }));
  fireEvent.click(within(await bar()).getByRole("button", { name: "Save draft" }));
  const choice = await within(await bar()).findByRole("button", { name: button });
  await waitFor(() => expect(choice).toBeEnabled());
  fireEvent.click(choice);
  await waitFor(() => expect(document.activeElement).toHaveTextContent(new RegExp(`^${focused}$`)));
  expect(document.activeElement).not.toBe(document.body);
  expect(screen.getByText(status)).toBeInTheDocument();
});
