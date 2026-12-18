import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { saveStaffDownload } from "../../lib/api/requests";
import { QuizAttempts } from "./QuizAttempts";

vi.mock("../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api")>(), staffRequest: vi.fn(),
}));
vi.mock("../../lib/api/requests", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api/requests")>(), saveStaffDownload: vi.fn(),
}));

it("pages through attempts and exports every match for the current filters", async () => {
  vi.mocked(staffRequest).mockImplementation(async path => {
    const member = path.includes("search=") ? "Ada" : path.includes("page=2") ? "Member from page two" : "First member";
    return {
      count: path.includes("search=") ? 1 : 205, next: "/next", previous: null, truncated: true,
      results: [{ id: 1, number: 1, quiz_revision: 1, status: "failed", submitted_at: "2026-01-01T00:00:00Z", member_name: member }],
    };
  });
  vi.mocked(saveStaffDownload).mockResolvedValue(undefined);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><QuizAttempts makerspaceId={1} quizId={4} /></QueryClientProvider>);
  await screen.findByText("First member");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByText("Member from page two");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Ada" } });
  await screen.findByText("Ada");
  fireEvent.click(screen.getByRole("button", { name: "Download attempts CSV" }));
  await waitFor(() => expect(saveStaffDownload).toHaveBeenCalledWith(
    "/admin/makerspaces/1/quizzes/4/attempts/export?search=Ada", "quiz-4-attempts.csv",
  ));
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/quizzes/4/attempts?search=Ada");
});
