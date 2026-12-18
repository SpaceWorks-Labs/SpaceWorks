import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StepDialog } from "./StepDialog";

const { upload } = vi.hoisted(() => ({ upload: vi.fn() }));
vi.mock("./repairsApi", () => ({ uploadIssuePhoto: upload }));

it("lets a technician retry after a failed photo upload instead of locking the form (UX-B 1.0.0)", async () => {
  upload.mockRejectedValueOnce(new Error("The photo store is unavailable.")).mockResolvedValueOnce({ object_key: "k" });
  const onSubmit = vi.fn();
  render(<StepDialog title="Mark fixed" submitLabel="Mark fixed" makerspaceId={7} pending={false} onClose={() => {}} onSubmit={onSubmit}
    fields={[{ name: "remark", label: "Remark", kind: "text", required: true }, { name: "photos", label: "Photos", kind: "photos" }]} />);
  fireEvent.change(screen.getByLabelText("Remark"), { target: { value: "Replaced the fuse" } });
  fireEvent.change(screen.getByLabelText("Photos"), { target: { files: [new File(["x"], "a.jpg", { type: "image/jpeg" })] } });
  fireEvent.click(screen.getByRole("button", { name: "Mark fixed" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The photo store is unavailable.");
  expect(screen.getByLabelText("Remark")).toHaveValue("Replaced the fuse");
  const submit = screen.getByRole("button", { name: "Mark fixed" });
  expect(submit).toBeEnabled();
  fireEvent.click(submit);
  await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({ remark: "Replaced the fuse", photos: [{ object_key: "k" }] }));
});
