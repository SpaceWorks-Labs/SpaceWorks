import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { PhotoCleanup } from "../PhotoCleanup";
import { myCardsKey, type MyCard } from "../api";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const card = { id: 4, kind: "event_card", photo_set: true, photo_cleanup_available: true } as MyCard;
const path = "/member/cards/event_card/4/photo";
const jobPath = "/member/card-jobs/10";
const candidate = "https://files.example.test/candidate.jpg";
const job = { id: 10, state: "succeeded" };

async function preview() {
  fireEvent.click(screen.getByRole("button", { name: "Clean up the background" }));
  expect(await screen.findByAltText("Your photo with a cleaned background")).toHaveAttribute("src", candidate);
}
function accept() {
  fireEvent.click(screen.getByRole("button", { name: "Use the cleaned photo" }));
  return screen.getByRole("dialog", { name: "Use the cleaned photo?" });
}

it("confirms replacing the original, sends one decision and refreshes every card view", async () => {
  let finish!: () => void;
  request.mockImplementation(async (url) => {
    if (url === path + "/cleanup" || url === jobPath) return job;
    if (url === jobPath + "/result") return { url: candidate };
    await new Promise<void>(resolve => { finish = resolve; });
  });
  const invalidate = vi.spyOn(show(<PhotoCleanup card={card} />), "invalidateQueries");
  await preview();
  let dialog = accept();
  expect(within(dialog).getByText("Using the cleaned photo deletes the original. This can't be undone.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[path + "/cleanup", { method: "POST" }], [jobPath], [jobPath + "/result"]]);
  dialog = accept();
  const confirm = within(dialog).getByRole("button", { name: "Use the cleaned photo" });
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(confirm);
  expect(request.mock.calls.filter(([url]) => url === path + "/accept")).toEqual([
    [path + "/accept", { method: "POST", body: '{"job_id":10}' }],
  ]);
  finish();
  expect(await screen.findByText("The cleaned photo is on your card now.")).toBeVisible();
  for (const queryKey of [myCardsKey, ["member", "card-image"], ["member", "card-face"]]) {
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey }));
  }
});

it("explains a failed cleanup and can start a fresh job", async () => {
  let starts = 0;
  request.mockImplementation(async (url) => {
    if (url === path + "/cleanup") { starts++; return job; }
    if (url === jobPath) return starts === 1 ? { ...job, state: "failed" } : job;
    return { url: candidate };
  });
  show(<PhotoCleanup card={card} />);
  fireEvent.click(screen.getByRole("button", { name: "Clean up the background" }));
  expect(await screen.findByText("The clean-up didn't finish. Your photo is unchanged; try again later.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByAltText("Your photo with a cleaned background")).toHaveAttribute("src", candidate);
  expect(request.mock.calls.filter(([url]) => url === path + "/cleanup")).toEqual([
    [path + "/cleanup", { method: "POST" }], [path + "/cleanup", { method: "POST" }],
  ]);
});

it("shows missing cleanup configuration without Retry", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { detail: "Photo clean-up is not set up on this server." }));
  show(<PhotoCleanup card={card} />);
  fireEvent.click(screen.getByRole("button", { name: "Clean up the background" }));
  expect(await screen.findByText("Photo clean-up is not set up on this server.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("shows a concealed stale candidate refusal within the confirmation", async () => {
  request.mockImplementation(async (url) => {
    if (url === path + "/cleanup" || url === jobPath) return job;
    if (url === jobPath + "/result") return { url: candidate };
    throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  });
  show(<PhotoCleanup card={card} />);
  await preview();
  const dialog = accept();
  fireEvent.click(within(dialog).getByRole("button", { name: "Use the cleaned photo" }));
  expect(await within(dialog).findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
});

it("drops a candidate made from a replaced photo and lets the holder start again", async () => {
  request.mockImplementation(async (url) => {
    if (url === path + "/cleanup" || url === jobPath) return job;
    if (url === jobPath + "/result") return { url: candidate };
    throw new StructuredApiError(409, { code: "card_photo_changed", detail: "Photo changed." });
  });
  const client = show(<PhotoCleanup card={card} />);
  await preview();
  fireEvent.click(within(accept()).getByRole("button", { name: "Use the cleaned photo" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Your card photo changed. Start a new clean-up to use the current photo.");
  expect(client.getMutationCache().getAll().at(-1)?.state.error).toMatchObject({ status: 409, code: "card_photo_changed" });
  expect(screen.queryByAltText("Your photo with a cleaned background")).toBeNull();
  expect(screen.getByRole("button", { name: "Clean up the background" })).toBeEnabled();
});
