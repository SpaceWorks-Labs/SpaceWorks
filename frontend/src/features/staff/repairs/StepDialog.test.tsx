import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StepDialog, type StepField } from "./StepDialog";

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

it("keeps what was typed when the list to choose from arrives late, and sends the choice it shows (screens-04 L4)", async () => {
  const onSubmit = vi.fn();
  const amount: StepField = { name: "quantity", label: "How many", kind: "number", required: true, initial: "1" };
  const step = (item: StepField) => <StepDialog title="Part used" submitLabel="Take from stock" fields={[item, amount]} makerspaceId={4} pending={false} onSubmit={onSubmit} onClose={vi.fn()} />;
  const view = render(step({ name: "product_id", label: "Item", kind: "number", required: true }));
  fireEvent.change(screen.getByLabelText("How many"), { target: { value: "5" } });
  view.rerender(step({ name: "product_id", label: "Item", kind: "select", required: true, options: [{ value: "3", label: "Bolt" }] }));
  fireEvent.click(screen.getByRole("button", { name: "Take from stock" }));
  await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({ product_id: "3", quantity: 5 }));
});
