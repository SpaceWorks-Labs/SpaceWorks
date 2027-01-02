/** The line being counted on the stock count screen, and what a scan, a pick or a saved line does to it. */
export type CountForm = {
  mode: "product" | "asset"; productId: string; assetId: string; containerId: string; counted: string;
  /** screens-02a F1: a unit is either here or missing. */
  present: boolean;
  scannedAsset: string;
  /** Empty means the person still has to choose: the records do not say, or a blind count hides what they say. */
  condition: string;
  /** What the records say about the selected unit; empty when unknown or hidden. */
  recorded: string;
  notes: string;
};

export const EMPTY_COUNT: CountForm = { mode: "product", productId: "", assetId: "", containerId: "", counted: "0",
  present: true, scannedAsset: "", condition: "available", recorded: "", notes: "" };

const hasItem = (form: CountForm) => Boolean(form.mode === "asset" ? form.assetId : form.productId);
/** What was typed for one item never moves on to the next; what was typed before any item was chosen stays. */
const leaveItem = (form: CountForm): CountForm => hasItem(form) ? { ...EMPTY_COUNT, mode: form.mode, containerId: form.containerId } : form;

export function changeMode(form: CountForm, mode: CountForm["mode"]): CountForm {
  return { ...leaveItem(form), mode, productId: form.productId, assetId: "", present: true, scannedAsset: "", condition: "available", recorded: "" };
}

export function chooseProduct(form: CountForm, productId: string, scanned = false): CountForm {
  if (form.productId === productId && !(scanned && form.mode === "asset")) return scanned && form.counted === "0" ? { ...form, counted: "1" } : form;
  const next: CountForm = { ...leaveItem(form), productId, assetId: "", present: true, scannedAsset: "", recorded: "" };
  if (!scanned) return next;
  return { ...next, mode: "product", condition: next.condition || "available", counted: next.counted === "0" ? "1" : next.counted };
}

/** A damaged unit stays damaged until the person says otherwise: counting it as here must not make it lendable. */
export function chooseUnit(form: CountForm, productId: string, assetId: string, status: string, scanned = false): CountForm {
  if (form.mode === "asset" && assetId && form.assetId === assetId) {
    return scanned ? { ...form, present: true, scannedAsset: assetId, condition: form.condition === "lost" ? "" : form.condition } : form;
  }
  const known = status === "available" || status === "damaged";
  return { ...leaveItem(form), mode: "asset", productId, assetId, present: true, scannedAsset: scanned ? assetId : "",
    condition: assetId ? (known ? status : "") : "available", recorded: status };
}

/** Clear only what was sent. An item scanned or an entry changed while the line was saving is the next line. */
export function afterRecord(form: CountForm, sent: CountForm): CountForm {
  const unchanged = (Object.keys(sent) as (keyof CountForm)[]).every(key => key === "containerId" || form[key] === sent[key]);
  if (!unchanged) return form;
  return { ...EMPTY_COUNT, mode: form.mode, containerId: form.containerId === sent.containerId ? "" : form.containerId };
}
