import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { MachineRequiredQuiz } from "./MachineRequiredQuiz";

vi.mock("../../lib/api", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api")>(), staffRequest: vi.fn(),
}));

it("saves a scoped test requirement and displays the setting returned by the API", async () => {
  const test = { id: 8, title: "Laser safety" };
  let required: typeof test | null = null;
  vi.mocked(staffRequest).mockImplementation(async (_path, options) => {
    if (options?.method === "PATCH") required = test;
    return { count: 1, results: [test], required_quiz: required, quizzes_enabled: true };
  });
  render(<QueryClientProvider client={new QueryClient()}><MachineRequiredQuiz machineId={3} /></QueryClientProvider>);
  await screen.findByRole("option", { name: "Laser safety" });
  fireEvent.change(screen.getByLabelText("Test to require"), { target: { value: "8" } });
  fireEvent.click(screen.getByRole("button", { name: "Require test" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
    "/admin/machines/3/required-quiz", { method: "PATCH", body: '{"quiz_id":8}' },
  ));
  expect(await screen.findByText("Members must pass Laser safety before using this machine.")).toBeVisible();
});
