// screens-05 F19, F22: a failed save never offers to throw the work away, and a grey button says why.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { TenantProvider } from "../../../lib/tenant";
import { SubmissionEditor } from "./SubmissionEditor";
import { useSubmission, useSubmissionCommand } from "./api";

vi.mock("./api", async original => ({ ...await original<typeof import("./api")>(), useSubmission: vi.fn(), useSubmissionCommand: vi.fn() }));
const mutateAsync = vi.fn(), reset = vi.fn(), refetch = vi.fn();
const command = (over: object = {}) => vi.mocked(useSubmissionCommand).mockReturnValue({ mutateAsync, reset, isPending: false, isError: false, error: null,
  ...over } as unknown as ReturnType<typeof useSubmissionCommand>);
const submission = (over: object = {}) => vi.mocked(useSubmission).mockReturnValue({ data: { id: 1, event_id: 42, version: 3, state: "draft",
  project: { title: "Sensor" }, snapshot_id: null, allowed_actions: ["save", "submit"], ...over }, isLoading: false, isError: false, refetch } as unknown as ReturnType<typeof useSubmission>);
beforeEach(() => { vi.clearAllMocks(); submission(); command(); mutateAsync.mockResolvedValue({ id: 1, version: 4, state: "draft" }); });
const page = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/m/lab/member"]}><TenantProvider>
  <SubmissionEditor scope={{ accountId: 18, makerspaceId: 9, eventId: 42, teamId: 7 }} uploadOrigins={[]} formats={[]} /></TenantProvider></MemoryRouter></QueryClientProvider>);

it("retries a save that did not reach the server", () => {
  command({ isError: true, error: new StructuredApiError(503, { detail: "Down" }), variables: { action: "save" } });
  page();
  expect(screen.queryByRole("button", { name: /Reload server version/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Retry/ }));
  expect(mutateAsync).toHaveBeenCalledWith(expect.objectContaining({ action: "save" }));
});

it("asks before a newer version replaces the draft", () => {
  command({ isError: true, error: new StructuredApiError(409, { code: "stale_version" }), variables: { action: "save" } });
  page();
  fireEvent.click(screen.getByRole("button", { name: /Reload server version/ }));
  expect(refetch).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Load the newer version?" })).getByRole("button", { name: "Load the newer version" }));
  expect(refetch).toHaveBeenCalledOnce();
});

it("names a withdrawal that failed", () => {
  command({ isError: true, error: new StructuredApiError(503, {}), variables: { action: "withdraw" } });
  page();
  expect(screen.getByText("Your submission was not withdrawn.")).toBeVisible();
});

it("asks before the page is left with unsaved work", () => {
  const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
  page();
  fireEvent.change(screen.getByRole("textbox", { name: "Project title" }), { target: { value: "Better sensor" } });
  const link = document.body.appendChild(Object.assign(document.createElement("a"), { href: "/elsewhere" }));
  link.click();
  expect(ask).toHaveBeenCalledOnce();
  link.remove();
});

it("says why the project cannot be submitted", () => {
  submission({ project: { title: "" } });
  page();
  expect(screen.getByRole("button", { name: "Submit project" })).toHaveAccessibleDescription("Give your project a title first.");
  expect(screen.getByRole("button", { name: "Save draft" })).toHaveAccessibleDescription("There are no changes to save.");
});
