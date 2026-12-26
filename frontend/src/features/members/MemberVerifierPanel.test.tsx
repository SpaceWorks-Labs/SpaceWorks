import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { MemberVerifierPanel } from "./MemberVerifierPanel";
vi.mock("../../lib/api", () => ({ memberRequest: vi.fn() }));
function show() { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><MemberVerifierPanel makerspaceId={3} /></QueryClientProvider>); }
describe("MemberVerifierPanel", () => {
  beforeEach(() => { vi.mocked(memberRequest).mockReset(); });
  it("verifies and removes verification through the existing service endpoints", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path, options) => options?.method === "POST"
      ? { display_name: "Guest" } : { results: [], next: null });
    show();
    expect(screen.getByText("Verify member")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
    fireEvent.click(screen.getByText("Verify member")); await screen.findByText("Verification recorded for Guest.");
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/verification", { method: "POST", body: JSON.stringify({ membership_id: 12, verified: true }) });
    fireEvent.click(screen.getByText("Remove verification…"));
    expect(vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(1);
    fireEvent.click(await screen.findByRole("button", { name: "Remove verification" })); await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/verification", { method: "POST", body: JSON.stringify({ membership_id: 12, verified: false }) }));
    await screen.findByText("Verification removed for Guest.");
  });
  it("lists pending verifications and selects one for the existing workflow", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ results: [{ membership_id: 12, display_name: "Ada", username: "ada" }], next: null });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Ada (@ada)" }));
    expect(screen.getByLabelText("Membership ID")).toHaveValue("12");
    expect(screen.getByRole("button", { name: "Verify member" })).toBeEnabled();
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/verification?page=1");
  });
  it("names an ID that is not a whole number at the box and sends exactly the number typed (line-web-04b-r5)", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path, options) => options?.method === "POST"
      ? { display_name: "Guest" } : { results: [], next: null });
    show();
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "1.5" } });
    expect(screen.getByText("Enter a whole number.")).toBeVisible();
    expect(screen.getByText("Verify member")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "0" } });
    expect(screen.getByText("Enter 1 or more.")).toBeVisible();
    expect(screen.getByText("Verify member")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: " 12 " } });
    fireEvent.click(screen.getByText("Verify member")); await screen.findByText("Verification recorded for Guest.");
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/verification", { method: "POST", body: JSON.stringify({ membership_id: 12, verified: true }) });
  });
  it("shows a scoped refusal without inventing a result", async () => {
    vi.mocked(memberRequest).mockImplementation(async (_path, options) => {
      if (options?.method === "POST") throw new Error("Not found");
      return { results: [], next: null };
    });
    show();
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
    fireEvent.click(screen.getByText("Verify member"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not found");
  });
});
