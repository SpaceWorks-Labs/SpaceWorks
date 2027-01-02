import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApiClientSecretReveal } from "./ApiClientSecretReveal";

afterEach(() => { vi.unstubAllGlobals(); });

it("P4-F7: a refused clipboard tells the user to copy the secret before Done", async () => {
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error("denied")) } });
  render(<ApiClientSecretReveal secret="s3cret" onDismiss={vi.fn()} />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Copy" })); });
  expect(screen.getByText(/Couldn't copy\. Select the secret above/)).toBeInTheDocument();
});

it("P4-F7: a successful copy is confirmed", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  render(<ApiClientSecretReveal secret="s3cret" onDismiss={vi.fn()} />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Copy" })); });
  expect(writeText).toHaveBeenCalledWith("s3cret");
  expect(screen.getByText("Copied.")).toBeInTheDocument();
});
