import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { API_V1_URL } from "../../../lib/api/client";
import { guideKey, MachineTypeGuide, type GuideMoment, type TypeGuide } from "../MachineTypeGuide";

const guidePath = `${API_V1_URL}/member/makerspaces/1/machine-types/9/guide`;
const documentPath = `${API_V1_URL}/member/machine-type-documents/4/url`;
const signedUrl = "https://signed.test/laser";
const tryAgain = "Couldn't open that document. Try again.";
const guide: TypeGuide = {
  machine_type_id: 9, machine_type_name: "Laser", training_notes: "Wear eye protection.",
  notes_at_session_start: true, notes_at_job_request: false,
  documents: [{ id: 4, title: "Laser manual", content_type: "application/pdf", size_bytes: 1000 }],
};
const replace = vi.fn();
const close = vi.fn();
const fetchMock = vi.fn<typeof fetch>();
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
});

beforeEach(() => {
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://signed.test");
  fetchMock.mockReset().mockImplementation(async url => {
    if (url === guidePath) return json(guide);
    throw new Error(`Unexpected request: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  replace.mockReset(); close.mockReset();
  vi.spyOn(window, "open").mockReturnValue({
    opener: window, location: { replace }, close, document: document.implementation.createHTMLDocument(),
  } as unknown as Window);
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function show(when?: GuideMoment, typeId: number | undefined = 9) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const view = render(<QueryClientProvider client={client}>
    <MachineTypeGuide makerspaceId={1} typeId={typeId} when={when} />
  </QueryClientProvider>);
  return { ...view, client };
}

function expectDocumentGet() {
  const requests = fetchMock.mock.calls.filter(([url]) => url === documentPath);
  expect(requests).toHaveLength(1);
  expect(requests[0][1]?.method ?? "GET").toBe("GET");
  expect(requests[0][1]?.body).toBeUndefined();
}

it("opens the signed document once on a double click and keeps the cached guide", async () => {
  const { client } = show();
  const button = await screen.findByRole("button", { name: "Laser manual" });
  let returnLink!: (response: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise(resolve => { returnLink = resolve; }));
  act(() => {
    fireEvent.click(button);
    fireEvent.click(button);
  });
  await waitFor(() => expect(button).toBeDisabled());
  expectDocumentGet();
  expect(window.open).toHaveBeenCalledExactlyOnceWith("", "_blank");
  expect(replace).not.toHaveBeenCalled();

  returnLink(json({ url: signedUrl }));
  await waitFor(() => expect(button).toBeEnabled());
  expect(replace).toHaveBeenCalledExactlyOnceWith(signedUrl);
  expectDocumentGet();
  expect(client.getQueryData(guideKey(1, 9))).toEqual(guide);
  expect(fetchMock.mock.calls.filter(([url]) => url === guidePath)).toHaveLength(1);
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "machines is turned off for this makerspace.", "machines is turned off for this makerspace."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [429, "throttled", "Request was throttled.", "Request was throttled."],
] as const)("shows the exact %s %s refusal when opening a document", async (status, code, detail, message) => {
  const { client } = show();
  const button = await screen.findByRole("button", { name: "Laser manual" });
  fetchMock.mockResolvedValueOnce(json({ code, detail }, status));
  fireEvent.click(button);

  expect((await screen.findByRole("alert")).textContent).toBe(message);
  expect(screen.queryByText(tryAgain)).not.toBeInTheDocument();
  expect(close).toHaveBeenCalledOnce();
  expect(replace).not.toHaveBeenCalled();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expectDocumentGet();
});

it("keeps the try-again message for 503 storage_unavailable and can open after recovery", async () => {
  const { client } = show();
  const button = await screen.findByRole("button", { name: "Laser manual" });
  fetchMock.mockResolvedValueOnce(json({ code: "storage_unavailable", detail: "Machine document storage is unavailable." }, 503));
  fireEvent.click(button);

  expect((await screen.findByRole("alert")).textContent).toBe(tryAgain);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "storage_unavailable" });
  expect(close).toHaveBeenCalledOnce();
  expect(replace).not.toHaveBeenCalled();
  expectDocumentGet();

  fetchMock.mockResolvedValueOnce(json({ url: signedUrl }));
  fireEvent.click(button);
  await waitFor(() => expect(replace).toHaveBeenCalledExactlyOnceWith(signedUrl));
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  expect(fetchMock.mock.calls.filter(([url]) => url === documentPath)).toHaveLength(2);
});

it("keeps the try-again message when the document request gets no response", async () => {
  show();
  const button = await screen.findByRole("button", { name: "Laser manual" });
  fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
  fireEvent.click(button);

  expect((await screen.findByRole("alert")).textContent).toBe(tryAgain);
  expect(close).toHaveBeenCalledOnce();
  expect(replace).not.toHaveBeenCalled();
  expectDocumentGet();
});

it.each([
  [403, "permission_denied"], [404, "not_found"], [404, "module_disabled"],
] as const)("renders nothing when the guide read is refused with %s %s", async (status, code) => {
  fetchMock.mockResolvedValueOnce(json({ code, detail: "Guide is unavailable." }, status));
  const { client, container } = show();

  await waitFor(() => expect(client.getQueryState(guideKey(1, 9))?.error).toMatchObject({ status, code }));
  expect(container).toBeEmptyDOMElement();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe(guidePath);
  expect(init?.method ?? "GET").toBe("GET");
  expect(init?.body).toBeUndefined();
  expect(window.open).not.toHaveBeenCalled();
});

it("hides previously loaded training material after a refused refresh", async () => {
  const { client, container } = show();
  expect(await screen.findByText("Wear eye protection.")).toBeVisible();
  fetchMock.mockResolvedValueOnce(json({ code: "permission_denied", detail: "You do not have permission to perform this action." }, 403));
  await act(async () => { await client.invalidateQueries({ queryKey: guideKey(1, 9) }); });
  expect(client.getQueryState(guideKey(1, 9))?.error).toMatchObject({ status: 403, code: "permission_denied" });
  await waitFor(() => expect(container).toBeEmptyDOMElement());
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([guidePath, guidePath]);
});

it("renders nothing and sends no request while the machine type is unknown", () => {
  const { container } = show("always", 0);
  expect(container).toBeEmptyDOMElement();
  expect(fetchMock).not.toHaveBeenCalled();
});

it("renders no box during loading or when the guide has no content", async () => {
  let returnGuide!: (response: Response) => void;
  fetchMock.mockImplementationOnce(() => new Promise(resolve => { returnGuide = resolve; }));
  const { client, container } = show();
  expect(container).toBeEmptyDOMElement();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));

  returnGuide(json({ ...guide, training_notes: "   ", documents: [] }));
  await waitFor(() => expect(client.getQueryState(guideKey(1, 9))?.status).toBe("success"));
  expect(container).toBeEmptyDOMElement();
});

it("can show training notes and documents independently", async () => {
  fetchMock.mockResolvedValueOnce(json({ ...guide, documents: [] }));
  const { client } = show();
  expect(await screen.findByText("Wear eye protection.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Laser manual" })).not.toBeInTheDocument();

  act(() => { client.setQueryData(guideKey(1, 9), { ...guide, training_notes: "" }); });
  expect(await screen.findByRole("button", { name: "Laser manual" })).toBeVisible();
  expect(screen.queryByText("Wear eye protection.")).not.toBeInTheDocument();
});

it.each([
  ["session_start", "notes_at_session_start"], ["job_request", "notes_at_job_request"],
] as const)("honours the %s visibility setting", async (moment, flag) => {
  fetchMock.mockResolvedValueOnce(json({ ...guide, [flag]: false }));
  const { client, container } = show(moment);

  await waitFor(() => expect(client.getQueryState(guideKey(1, 9))?.status).toBe("success"));
  expect(container).toBeEmptyDOMElement();
  act(() => client.setQueryData(guideKey(1, 9), { ...guide, [flag]: true }));
  expect(await screen.findByText("Wear eye protection.")).toBeVisible();
});
