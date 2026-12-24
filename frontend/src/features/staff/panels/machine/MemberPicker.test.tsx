import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { SessionMemberSelect } from "./sessions/SessionMemberSelect";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const asha = { user_id: 7, display_name: "Asha Rao", username: "asha" };
const ravi = { user_id: 8, display_name: "Ravi Nair", username: "ravi" };
function Picker() {
  const [value, setValue] = useState("");
  return <SessionMemberSelect machineId={3} value={value} onChange={setValue} />;
}
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Picker /></QueryClientProvider>);

describe("machine member picker (screens-02b F11)", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("keeps the chosen person when a later search no longer lists them", async () => {
    staffRequest.mockImplementation(async (path: string) => path.endsWith("q=ravi") ? { count: 1, results: [ravi] } : { count: 2, results: [asha, ravi] });
    show();
    await screen.findByRole("option", { name: "Asha Rao" });
    fireEvent.change(screen.getByLabelText("Member"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Find member"), { target: { value: "ravi" } });
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/3/usage-candidates?q=ravi"));
    await screen.findByRole("option", { name: "Ravi Nair" });
    expect(screen.getByLabelText("Member")).toHaveDisplayValue("Asha Rao");
  });

  it("asks the server once for a typed word, not once per letter", async () => {
    staffRequest.mockResolvedValue({ count: 0, results: [] });
    show();
    for (const value of ["r", "ra", "rav", "ravi"]) fireEvent.change(screen.getByLabelText("Find member"), { target: { value } });
    expect(await screen.findByText("No member matches ravi.")).toBeVisible();
    expect(staffRequest.mock.calls.map(([path]) => path)).toEqual(["/admin/machines/3/usage-candidates?q=", "/admin/machines/3/usage-candidates?q=ravi"]);
  });

  it("shows a failed search with a way to try again", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Try later." }));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
  });
});
