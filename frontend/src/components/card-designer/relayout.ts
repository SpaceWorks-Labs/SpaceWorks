// Re-layout when the card changes size or orientation (portrait <-> landscape): instead of stretching every layer by the
// width and height ratios (which squashes photos and text boxes), each layer is re-placed by what it is. BOTH sides move
// together (a design has one page size). Heuristic by nature, so the designer offers undo and a "Stretch instead" button.
//
// Per side: (1) layers touching an edge keep that edge (and span the full width or height if they spanned it); (2) photos, QR
// codes, barcodes, logos, icons and images keep their aspect, scaled by the square root of the area ratio (QR kept above its
// scannable minimum); (3) text boxes scale their width with the page and keep their font size; (4) centres map by their
// normalised position and are clamped into the safe area; (5) a few greedy passes in reading order push overlapping text and photo
// layers apart; (6) a perforation turns with the page. Rotations are kept.
import { isQrKind } from "./qrKinds";
import type { CardDocument, Guides, Layer, Side } from "./cardTypes";
import { clamp, qrMinimum, round1, SAFE_AREA_MM, stockSize } from "./cardGeometry";

const EDGE_MM = 0.15;
const TEXT_KINDS = new Set(["text", "data_field", "signature", "signature_row", "certificate_id"]);
const KEEP_ASPECT = new Set(["photo", "desk_qr", "verify_qr", "checkin_qr", "barcode", "logo", "icon", "image", "seal", "shape"]);
const PUSHABLE = new Set(["text", "data_field", "photo", "signature", "signature_row", "certificate_id", "barcode"]);
const PASSES = 12;
const GAP_MM = 0.5;
const MIN_SHRINK = 0.4;
const MIN_PHOTO_SHRINK = 0.6;

type Box = { x: number; y: number; w: number; h: number };
type Placed = { layer: Layer; box: Box; anchored: boolean };

const isQr = (layer: Layer) => isQrKind(layer.kind);
/** A line or hairline divider: thin on one axis, so it scales along its long axis instead of keeping its aspect. */
const isLine = (layer: Layer) => layer.kind === "shape" && (layer.w_mm / Math.max(layer.h_mm, 0.01) > 6 || layer.h_mm / Math.max(layer.w_mm, 0.01) > 6);

function placeLayer(layer: Layer, old: { w: number; h: number }, next: { w: number; h: number }, safe: number, stock: string): Placed {
  const ratio = Math.sqrt((next.w * next.h) / (old.w * old.h));
  const touches = {
    left: layer.x_mm <= EDGE_MM, right: layer.x_mm + layer.w_mm >= old.w - EDGE_MM,
    top: layer.y_mm <= EDGE_MM, bottom: layer.y_mm + layer.h_mm >= old.h - EDGE_MM,
  };
  const anchored = (touches.left || touches.right || touches.top || touches.bottom) && layer.kind !== "text" && layer.kind !== "data_field";
  let w = layer.w_mm, h = layer.h_mm;
  if (layer.kind === "perforation") {
    const thin = Math.min(layer.w_mm, layer.h_mm);
    const vertical = (layer.orientation ?? (layer.h_mm >= layer.w_mm ? "vertical" : "horizontal")) === "vertical";
    // The perforation turns with the page: a vertical tear line becomes horizontal and spans the new width.
    const turned = old.w > old.h !== next.w > next.h ? !vertical : vertical;
    const u = (layer.x_mm + layer.w_mm / 2) / old.w, v = (layer.y_mm + layer.h_mm / 2) / old.h;
    const box = turned ? { x: clamp(u * next.w - thin / 2, 0, next.w - thin), y: 0, w: thin, h: next.h }
      : { x: 0, y: clamp(v * next.h - thin / 2, 0, next.h - thin), w: next.w, h: thin };
    return { layer: { ...layer, orientation: turned ? "vertical" : "horizontal" }, box, anchored: true };
  }
  if (anchored && (touches.left && touches.right)) w = next.w;
  else if (isQr(layer)) w = h = Math.min(next.w, next.h, Math.max(qrMinimum(stock), layer.w_mm * ratio));
  else if (TEXT_KINDS.has(layer.kind) || isLine(layer)) w = Math.min(next.w, layer.w_mm * (layer.w_mm >= layer.h_mm || TEXT_KINDS.has(layer.kind) ? next.w / old.w : 1));
  else if (KEEP_ASPECT.has(layer.kind) || anchored) { w = layer.w_mm * ratio; h = layer.h_mm * ratio; }
  if (anchored && touches.top && touches.bottom) h = next.h;
  else if (isLine(layer) && layer.h_mm > layer.w_mm) h = Math.min(next.h, layer.h_mm * next.h / old.h);
  else if (anchored && !isQr(layer) && !(touches.left && touches.right)) h = Math.min(h, next.h);
  if (!isQr(layer) && !isLine(layer) && KEEP_ASPECT.has(layer.kind) && !TEXT_KINDS.has(layer.kind)) {
    const fit = Math.min(1, next.w / w, next.h / h);
    w *= fit; h *= fit;
  }
  w = Math.min(w, next.w); h = Math.min(h, next.h);
  const cx = (layer.x_mm + layer.w_mm / 2) / old.w * next.w, cy = (layer.y_mm + layer.h_mm / 2) / old.h * next.h;
  let x = cx - w / 2, y = cy - h / 2;
  if (anchored) {
    if (touches.left && touches.right) x = 0; else if (touches.left) x = 0; else if (touches.right) x = next.w - w;
    if (touches.top && touches.bottom) y = 0; else if (touches.top) y = 0; else if (touches.bottom) y = next.h - h;
    x = clamp(x, 0, next.w - w); y = clamp(y, 0, next.h - h);
  } else {
    x = clamp(x, Math.min(safe, Math.max(0, next.w - w)), Math.max(Math.min(safe, Math.max(0, next.w - w)), next.w - safe - w));
    y = clamp(y, Math.min(safe, Math.max(0, next.h - h)), Math.max(Math.min(safe, Math.max(0, next.h - h)), next.h - safe - h));
  }
  return { layer, box: { x, y, w, h }, anchored };
}

const overlapArea = (a: Box, b: Box) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x))
  * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

const original = ({ layer }: Placed): Box => ({ x: layer.x_mm, y: layer.y_mm, w: layer.w_mm, h: layer.h_mm });
const apart = (low: number, lowSize: number, high: number) => low + lowSize <= high + 0.1;
const movable = (item: Placed) => !item.anchored && !item.layer.locked;

/** Push overlapping text/photo layers apart. Layers are taken in their ORIGINAL reading order (top to bottom, then left to
 *  right), not z-order, so a stack of lines keeps its order when the page gets shorter. Two steps: (1) a pair that was side
 *  by side originally goes side by side again (the right one moves right, a text box narrowing to fit); (2) what still
 *  overlaps is stacked: each layer sits below the layers above it that it overlaps. If a stack then runs off the bottom of
 *  the page, the tallest text box or photo in that stack is squeezed (text keeps 40 % of its height, a photo 60 % at its own aspect) and the stack is flowed
 *  again. Overlaps that existed in the original are left alone unless both layers are text (text on a photo or a badge is on
 *  purpose), and layers of one group may overlap. */
function separate(items: Placed[], next: { w: number; h: number }, safe: number) {
  const pushable = items.filter((item) => PUSHABLE.has(item.layer.kind) && !item.layer.hidden);
  const order = [...pushable].sort((a, b) => a.layer.y_mm - b.layer.y_mm || a.layer.x_mm - b.layer.x_mm);
  const bottom = Math.max(Math.min(safe, next.h), next.h - safe);
  const right = Math.max(Math.min(safe, next.w), next.w - safe);
  const start = new Map(order.map((item) => [item, item.box]));

  const resolvable = (earlier: Placed, later: Placed) => {
    if (earlier.layer.group && earlier.layer.group === later.layer.group) return false;
    const [oe, ol] = [original(earlier), original(later)];
    const shared = overlapArea(oe, ol);
    if (shared <= 0.1) return true;
    // They overlapped in the original. Two text boxes that merely collided are separated; a small layer sitting inside a much
    // larger one (a title box behind lines, text on a photo or a badge) is an overlay on purpose and is left alone.
    const [small, large] = oe.w * oe.h <= ol.w * ol.h ? [oe, ol] : [ol, oe];
    const overlay = shared >= 0.9 * small.w * small.h && small.w * small.h <= 0.5 * large.w * large.h;
    return TEXT_KINDS.has(earlier.layer.kind) && TEXT_KINDS.has(later.layer.kind) && !overlay;
  };
  const besideOriginally = (earlier: Placed, later: Placed) => {
    const [oe, ol] = [original(earlier), original(later)];
    return !(apart(oe.y, oe.h, ol.y) || apart(ol.y, ol.h, oe.y)) && (apart(oe.x, oe.w, ol.x) || apart(ol.x, ol.w, oe.x));
  };
  // Step 1: side by side stays side by side.
  for (let pass = 0; pass < PASSES; pass += 1) {
    let moved = false;
    order.forEach((later, index) => order.slice(0, index).forEach((earlier) => {
      if (!resolvable(earlier, later) || overlapArea(earlier.box, later.box) <= 0.1 || !besideOriginally(earlier, later)) return;
      const [first, second] = original(earlier).x <= original(later).x ? [earlier, later] : [later, earlier];
      if (!movable(second)) return;
      const x = first.box.x + first.box.w + GAP_MM;
      const fitted = right - x;
      const text = TEXT_KINDS.has(second.layer.kind);
      if (x + second.box.w > right && (!text || fitted < MIN_SHRINK * second.layer.w_mm)) return;  // no room: step 2 stacks them
      second.box = { ...second.box, x, w: Math.min(second.box.w, fitted) };
      moved = true;
    }));
    if (!moved) break;
  }
  // Step 2: flow what still overlaps downward; squeeze the tallest text box of a stack that runs off the page.
  const flow = () => {
    const parents = new Map<Placed, Placed[]>();
    order.forEach((later, index) => {
      if (!movable(later)) return;
      let y = later.box.y;
      const above: Placed[] = [];
      for (const earlier of order.slice(0, index)) {
        if (!resolvable(earlier, later)) continue;
        const clash = overlapArea({ ...earlier.box }, { ...later.box, y }) > 0.1;
        if (clash) { y = earlier.box.y + earlier.box.h + GAP_MM; above.push(earlier, ...(parents.get(earlier) ?? [])); }
      }
      later.box = { ...later.box, y };
      parents.set(later, above);
    });
    return parents;
  };
  for (let round = 0; round < PASSES * 2; round += 1) {
    order.forEach((item) => { item.box = { ...item.box, y: start.get(item)!.y }; });
    const parents = flow();
    const over = order.find((item) => item.box.y + item.box.h > bottom + 0.05 && movable(item) && (parents.get(item)?.length ?? 0) > 0);
    if (!over) return;
    const shortfall = over.box.y + over.box.h - bottom;
    const floor = (item: Placed) => (item.layer.kind === "photo" ? MIN_PHOTO_SHRINK : MIN_SHRINK) * item.layer.h_mm;
    const squeezable = [over, ...(parents.get(over) ?? [])].filter((item) => (TEXT_KINDS.has(item.layer.kind) || item.layer.kind === "photo")
      && movable(item) && item.box.h - floor(item) > 0.05).sort((a, b) => b.box.h - a.box.h)[0];
    if (!squeezable) return;
    const cut = Math.min(shortfall, squeezable.box.h - floor(squeezable));
    const { x, w, h } = squeezable.box;
    // A photo keeps its aspect (it narrows about its centre); a text box only loses height.
    squeezable.box = squeezable.layer.kind === "photo"
      ? { ...squeezable.box, x: x + (w - w * (h - cut) / h) / 2, w: w * (h - cut) / h, h: h - cut } : { ...squeezable.box, h: h - cut };
    start.set(squeezable, squeezable.box);
  }
}

function relayoutSide(side: Side, next: { w: number; h: number }, safe: number, stock: string): Side {
  const old = { w: side.page_width_mm, h: side.page_height_mm };
  const placed = side.layers.map((layer) => placeLayer(layer, old, next, safe, stock));
  separate(placed, next, safe);
  const layers = placed.map(({ layer, box }): Layer => ({ ...layer, x_mm: round1(box.x), y_mm: round1(box.y), w_mm: round1(box.w), h_mm: round1(box.h) }));
  return { ...side, page_width_mm: next.w, page_height_mm: next.h, layers };
}

function relayoutGuides(guides: Guides | undefined, old: { w: number; h: number }, next: { w: number; h: number }): Guides | undefined {
  if (!guides) return guides;
  const slot = guides.punch_slot;
  return { ...guides,
    rulers: guides.rulers.map((ruler) => ({ ...ruler, at_mm: round1(ruler.at_mm * (ruler.axis === "x" ? next.w / old.w : next.h / old.h)) })),
    punch_slot: slot ? { ...slot, x_mm: round1(clamp((next.w - slot.w_mm) / 2, 0, Math.max(0, next.w - slot.w_mm))),
      y_mm: round1(clamp(slot.y_mm, 0, Math.max(0, next.h - slot.h_mm))) } : slot };
}

/** Change the stock (a size or an orientation) and re-place every layer on both sides by what it is. Same stock: unchanged. */
export function relayoutStock(document: CardDocument, stock: string, width?: number, height?: number): CardDocument {
  const size = stockSize(stock, width, height);
  const next = { w: size.width, h: size.height };
  const old = { w: document.front.page_width_mm, h: document.front.page_height_mm };
  if (Math.abs(next.w - old.w) < 0.01 && Math.abs(next.h - old.h) < 0.01 && stock === document.stock) return document;
  const safe = document.guides?.safe_mm ?? SAFE_AREA_MM;
  const moved: CardDocument = { ...document, stock, front: relayoutSide(document.front, next, safe, stock),
    back: relayoutSide(document.back, next, safe, stock), ...(document.guides ? { guides: relayoutGuides(document.guides, old, next) } : {}) };
  if (stock === "custom") return { ...moved, page_width_mm: next.w, page_height_mm: next.h };
  const { page_width_mm: _w, page_height_mm: _h, ...rest } = moved;
  return rest as CardDocument;
}

/** The same card turned the other way, re-laid out. `null` when the stock has no sideways twin. */
export function relayoutTurned(document: CardDocument, turned: string | null): CardDocument {
  if (document.stock === "custom") return relayoutStock(document, "custom", document.front.page_height_mm, document.front.page_width_mm);
  return turned && turned !== document.stock ? relayoutStock(document, turned) : document;
}
