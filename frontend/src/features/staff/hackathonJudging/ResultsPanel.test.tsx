import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api";
import { ResultsPanel } from "./ResultsPanel";
import type { Round } from "./types";

const request = vi.fn();
vi.mock("../../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../../lib/api")>()),
  staffRequest: (...args: unknown[]) => request(...args) }));

const row = (snapshot_id: number, title: string) => ({ snapshot_id, title, n: 3, rank: 1, score: "4", coverage_complete: true, warnings: [] });
const rounds = [{ id: 5, key: "final", state: "finalized", mode: "weighted_1_5", rows: [row(418, "Solar Kettle"), row(421, "Rain Map")] }] as unknown as Round[];
const award = (over: object) => ({ prize_id: 1, prize_name: "Best design", snapshot_id: 418, title: "Solar Kettle", rank: 1, public_requested: true, tie_reason: "", paid: false, ...over });
const finalized = (current_awards: object[]) => ({ id: 9, event_id: 2, version: 3, state: "published", allowed_actions: ["correct"],
  aggregates: { rounds: [{ round_id: 5, rows: [] }], awards: [] }, current_awards });
let result: object; let refusal: Error | null; let posts: { path: string; body: Record<string, unknown> }[];

beforeEach(() => { refusal = null; posts = [];
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") { posts.push({ path, body: JSON.parse(String(init.body)) }); if (refusal) throw refusal; return { id: 10, version: 4, state: "finalized" }; }
    if (path.includes("results/")) return result;
    if (path.includes("prizes/")) return { count: 1, next: null, previous: null, results: [{ id: 1, name: "Best design" }, { id: 2, name: "Best hack" }] };
    return { count: 0, next: null, previous: null, results: [] };
  }); });
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <ResultsPanel scope={{ makerspaceId: 1, eventId: 2, actorId: 3, context: "x" }} rounds={rounds} /></QueryClientProvider>);
async function startCorrection() {
  fireEvent.click(await screen.findByRole("checkbox", { name: /I reviewed integrity flags/ }));
  fireEvent.change(screen.getByLabelText("Correction reason"), { target: { value: "Typo" } });
}

it("starts a correction from the published winners, by name, and sends them all", async () => {
  result = finalized([award({}), award({ prize_id: 2, prize_name: "Best hack", snapshot_id: 421, title: "Rain Map" })]);
  mount(); await startCorrection();
  expect(await screen.findByRole("group", { name: "Award 2" })).toBeInTheDocument();
  expect(within(screen.getByRole("group", { name: "Award 1" })).getByRole("option", { name: "Solar Kettle" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Create result correction" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("The winners stay the same.")).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "Confirm" }));
  await waitFor(() => expect(posts).toHaveLength(1));
  expect(posts[0].body).toMatchObject({ round_ids: [5], expected_version: 3, awards: [{ prize_id: 1, snapshot_id: 418 }, { prize_id: 2, snapshot_id: 421 }] });
  expect(posts[0].body).not.toHaveProperty("no_awards");
});

it("says what taking away a paid winner does, and asks for an empty list explicitly", async () => {
  result = finalized([award({ paid: true })]);
  mount(); await startCorrection();
  fireEvent.click(await screen.findByRole("button", { name: "Remove award 1" }));
  fireEvent.click(screen.getByRole("button", { name: "Create result correction" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("Awards taken away")).toBeInTheDocument();
  expect(within(dialog).getByText(/already paid/)).toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "Take away every award" }));
  await waitFor(() => expect(posts[0]?.body).toMatchObject({ awards: [], no_awards: true }));
});

it("shows a refused save inside the open dialog", async () => {
  result = finalized([award({})]); refusal = new StructuredApiError(400, { detail: "The project is not eligible for this prize.", code: "invalid" });
  mount(); await startCorrection();
  fireEvent.click(screen.getByRole("button", { name: "Create result correction" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Confirm" }));
  expect(await within(screen.getByRole("dialog")).findByText(/not eligible for this prize/)).toBeInTheDocument();
});

it("marks a winner that can no longer win until another project is chosen (screens-03-r2 F3)", async () => {
  result = finalized([award({ eligible: false }), award({ prize_id: 2, prize_name: "Best hack", snapshot_id: 421, title: "Rain Map", eligible: true })]);
  mount();
  const first = await screen.findByRole("group", { name: "Award 1" });
  const sentence = "This project can no longer win. Choose another or remove this award.";
  expect(within(first).getByText(sentence)).toBeInTheDocument();
  expect(screen.getAllByText(sentence)).toHaveLength(1);
  fireEvent.change(within(first).getByLabelText("Winning frozen project"), { target: { value: "421" } });
  expect(screen.queryByText(sentence)).toBeNull();
});
