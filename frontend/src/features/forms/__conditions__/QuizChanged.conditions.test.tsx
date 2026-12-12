import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { apiError } from "../../../lib/api/errors";
import { MemberQuizzes } from "../MemberQuizzes";
import type { FormSchemaV2 } from "../types";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn() }));

const schema = (revision: number, label: string): FormSchemaV2 => ({ schema_version: 2, form_id: "quiz", revision, quiz: { pass_mark_percent: 70, max_attempts: 2, show_results: "score" }, questions: [
  { id: "c1", type: "single_choice", label, required: true, options: [{ id: "a", label: "Option A" }, { id: "b", label: "Option B" }], quiz: { points: 2 } }] });

describe("member test edited while it is open (decision 1133, quiz_changed)", () => {
  beforeEach(() => vi.mocked(memberRequest).mockReset());
  it("sends the revision it read, then reloads the new questions, clears answers and says no attempt was used", async () => {
    let revision = 2;
    vi.mocked(memberRequest).mockImplementation(async (rawPath: string, init?: RequestInit) => {
      const path = String(rawPath);
      if (init?.method === "POST") { revision = 3; throw apiError(409, { code: "quiz_changed", current_revision: 3, detail: "Edited." }); }
      if (path.endsWith("/attempts")) return { attempts_left: 2, results: [] };
      if (path.endsWith("/quizzes")) return { count: 1, results: [{ id: 7, title: "Laser safety", description: "", revision: 2, attempts_left: 2 }] };
      return { id: 7, title: "Laser safety", description: "", revision, attempts_left: 2, schema: schema(revision, revision === 2 ? "Old question" : "New question") };
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemberQuizzes makerspaceId={3} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Open Laser safety" }));
    fireEvent.click(await screen.findByLabelText("Option B"));
    fireEvent.click(screen.getByRole("button", { name: "Submit answers" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Submit answers" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/no attempt was used, so answer again/);
    const post = vi.mocked(memberRequest).mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body)).revision).toBe(2);
    await waitFor(() => expect(screen.getByLabelText("New question")).toBeInTheDocument());
    expect(screen.getByLabelText("Option B")).not.toBeChecked();
  });
});
