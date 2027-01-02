import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { memberRequest } from "../../lib/api";
import { listenToAnnouncer } from "../../test/announcer";
import { MemberQuizzes } from "./MemberQuizzes";
import { newQuizSchema } from "./quizApi";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));

// aud-a11y-r2 F10: "Attempts left" is part of the page, not a message; opening a test must not announce it.
it("announces nothing when a test opens with its attempts and state", async () => {
  const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: 3 };
  vi.mocked(memberRequest).mockImplementation(async (path: string) => {
    if (path.endsWith("/attempts")) return { attempts_left: 3, results: [] };
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    return { ...quiz, schema: newQuizSchema() };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<StrictMode><LiveAnnouncer><QueryClientProvider client={client}><MemberQuizzes makerspaceId={7} /></QueryClientProvider></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  fireEvent.click(await screen.findByRole("button", { name: "Open Shop safety" }));
  expect(await screen.findByText(/Attempts left/)).toBeVisible();
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(log.said).toEqual([]);
});
