import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { QuizVersions } from "./QuizVersions";
import { quizStaffApi, type SchemaDiff } from "./quizApi";

const versions = {
  current: 3,
  results: [3, 2, 1].map(revision => ({ revision, created_at: "2026-11-01T09:00:00Z", created_by: null })),
};
const diff: SchemaDiff = {
  from_revision: 2, to_revision: 3, added: [], removed: [], moved: [], sections: [], settings: [],
  changed: [{ id: "q1", label: "Safe handling", fields: { show_if: {}, quiz: {}, unfamiliar_key: {} } }],
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>
    <QuizVersions makerspaceId={3} quizId={7} />
  </QueryClientProvider>);
}

afterEach(() => vi.restoreAllMocks());

describe("QuizVersions", () => {
  it("shows a loader before the version history arrives", () => {
    vi.spyOn(quizStaffApi, "versions").mockImplementation(() => new Promise(() => {}));
    mount();
    expect(screen.getByText("Loading version history…")).toBeInTheDocument();
    expect(screen.queryByText("No saved versions yet.")).toBeNull();
  });

  it("shows an empty state without requesting a comparison", async () => {
    vi.spyOn(quizStaffApi, "versions").mockResolvedValue({ current: 1, results: [] });
    const compare = vi.spyOn(quizStaffApi, "diff");
    mount();
    expect(await screen.findByText("No saved versions yet.")).toBeInTheDocument();
    expect(compare).not.toHaveBeenCalled();
  });

  it("shows a comparison loader while both revision rows remain available", async () => {
    vi.spyOn(quizStaffApi, "versions").mockResolvedValue(versions);
    vi.spyOn(quizStaffApi, "diff").mockImplementation(() => new Promise(() => {}));
    mount();
    expect(await screen.findByText("Loading version comparison…")).toBeInTheDocument();
    expect(screen.getByText("Revision 3 · current")).toBeInTheDocument();
  });

  it("compares the chosen revision and uses display labels for changed fields", async () => {
    vi.spyOn(quizStaffApi, "versions").mockResolvedValue(versions);
    const compare = vi.spyOn(quizStaffApi, "diff").mockImplementation(async (_space, _quiz, from) => ({
      ...diff, from_revision: from,
    }));
    mount();
    const latest = await screen.findByRole("group", { name: "Changes from revision 2 to 3" });
    expect(within(latest).getByText("Changed: Safe handling (Conditions, Grading rules, Other setting)")).toBeInTheDocument();
    expect(within(latest).queryByText(/show_if|unfamiliar_key/)).toBeNull();
    const first = screen.getByText("Revision 1").closest("li")!;
    // Each row's button names its revision, so a screen reader can tell the buttons apart.
    const pick = within(first).getByRole("button", { name: "Compare with current: revision 1" });
    expect(pick).toHaveTextContent("Compare with current");
    expect(pick).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(pick);
    expect(await screen.findByRole("group", { name: "Changes from revision 1 to 3" })).toBeInTheDocument();
    expect(pick).toHaveAttribute("aria-pressed", "true");
    expect(compare).toHaveBeenLastCalledWith(3, 7, 1, 3);
  });
});
